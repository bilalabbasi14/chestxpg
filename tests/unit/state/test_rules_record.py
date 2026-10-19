"""Recording region answers, not-assessed regions, query status, writable negatives.

Spec §4.1, §4.5 (hard rules 1-3), §5.2; vocab R1, R2; decisions 0004, 0005.
"""

import pytest

from chestxpg.enums import Assertion, ConceptQueryStatus, FailureCode, RegionStatus, Side
from chestxpg.state import (
    OTHER_CONCEPT_ID,
    DropReason,
    RegionState,
    State,
    StudyNormal,
    concept_query_status,
    derive_study_normal,
    mark_not_assessed,
    merge_bilateral,
    record_region_answer,
    writable_negatives,
    yes_no_side,
)
from chestxpg.vocab import Vocabulary
from tests.unit.state.conftest import answer, entry, make_state, qsets, record, snapshot

A = Assertion
R, L, NA = Side.RIGHT, Side.LEFT, Side.NA

# ---------------------------------------------------------------------------
# concept_query_status
# ---------------------------------------------------------------------------


def test_query_status_from_region_state() -> None:
    state = make_state(
        {
            "region_right": RegionState(
                status=RegionStatus.ASSESSED,
                queried_concepts=["ALPHA"],
                not_assessed_concepts=["BETA"],
            )
        }
    )

    assert concept_query_status(state, "region_right", "ALPHA") is ConceptQueryStatus.QUERIED
    assert concept_query_status(state, "region_right", "BETA") is ConceptQueryStatus.NOT_ASSESSED
    assert concept_query_status(state, "region_right", "GAMMA") is ConceptQueryStatus.NOT_QUERIED


def test_query_status_unknown_region_raises_key_error() -> None:
    with pytest.raises(KeyError):
        concept_query_status(make_state(), "region_nowhere", "ALPHA")


# ---------------------------------------------------------------------------
# record_region_answer
# ---------------------------------------------------------------------------


def test_record_builds_entries_with_provenance(vocab: Vocabulary) -> None:
    answers = [
        answer("region_right", "ALPHA", A.PRESENT_DEFINITE, R, zone="upper"),
        answer("region_right", "GAMMA", A.ABSENT, R, from_yes_no=True),
    ]
    result = record(vocab, make_state(), ["region_right"], answers, call_id="call-7")

    assert result.dropped == []
    alpha, gamma = result.state.evidence
    assert (alpha.entry_id, gamma.entry_id) == ("call-7:0", "call-7:1")
    assert (alpha.concept, alpha.assertion, alpha.side, alpha.zone) == (
        "ALPHA",
        A.PRESENT_DEFINITE,
        R,
        "upper",
    )
    assert (gamma.concept, gamma.assertion) == ("GAMMA", A.ABSENT)
    for e in result.state.evidence:
        assert (e.region, e.source_node, e.input, e.call_id, e.derived_from) == (
            "region_right",
            "node_1",
            "full",
            "call-7",
            [],
        )


def test_entry_index_counts_dropped_answers(vocab: Vocabulary) -> None:
    answers = [
        answer("region_right", "DELTA", A.PRESENT_DEFINITE, R),  # dropped
        answer("region_right", "BETA", A.PRESENT_DEFINITE, R),
    ]
    (beta,) = record(vocab, make_state(), ["region_right"], answers, call_id="c9").state.evidence

    assert beta.entry_id == "c9:1"


def test_record_sets_region_assessed_and_queried(vocab: Vocabulary) -> None:
    result = record(vocab, make_state(), ["region_right"], [])
    region = result.state.regions["region_right"]

    assert region.status is RegionStatus.ASSESSED
    assert region.queried_concepts == ["ALPHA", "BETA", "GAMMA", "OTHER"]
    assert result.state.regions["region_left"].status is RegionStatus.PENDING


def test_merged_node_records_each_regions_own_question_set(vocab: Vocabulary) -> None:
    """queried_concepts for r = r's own set, not the union (pleura never 'queried' a lung
    concept)."""
    result = record(vocab, make_state(), ["region_right", "region_mixed"], [])

    assert result.state.regions["region_right"].queried_concepts == [
        "ALPHA",
        "BETA",
        "GAMMA",
        "OTHER",
    ]
    assert result.state.regions["region_mixed"].queried_concepts == ["GAMMA", "DELTA", "OTHER"]
    assert (
        concept_query_status(result.state, "region_mixed", "ALPHA")
        is ConceptQueryStatus.NOT_QUERIED
    )


def test_merged_node_absent_follows_each_regions_yes_no_set(vocab: Vocabulary) -> None:
    answers = [
        answer("region_right", "ALPHA", A.ABSENT, R, from_yes_no=True),  # asked in right
        answer("region_mixed", "GAMMA", A.ABSENT, NA, from_yes_no=True),  # asked in mixed
        answer("region_mixed", "ALPHA", A.ABSENT, NA, from_yes_no=True),  # not asked in mixed
    ]
    result = record(vocab, make_state(), ["region_right", "region_mixed"], answers)

    kept = [(e.region, e.concept) for e in result.state.evidence]
    assert kept == [("region_right", "ALPHA"), ("region_mixed", "GAMMA")]
    assert [(d.answer.region, d.answer.concept, d.reason) for d in result.dropped] == [
        ("region_mixed", "ALPHA", DropReason.CONCEPT_NOT_IN_SET)
    ]


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        # absent for a concept outside the region's question set
        (
            answer("region_right", "DELTA", A.ABSENT, R, from_yes_no=True),
            DropReason.CONCEPT_NOT_IN_SET,
        ),
        (answer("region_right", "DELTA", A.ABSENT, R), DropReason.CONCEPT_NOT_IN_SET),
        # yes/no answer for an asked concept that has no yes/no question (not pertinent)
        (
            answer("region_right", "BETA", A.ABSENT, R, from_yes_no=True),
            DropReason.CONCEPT_NOT_IN_SET,
        ),
        # absent from the findings list: no explicit question was asked
        (answer("region_right", "ALPHA", A.ABSENT, R), DropReason.ABSENT_NOT_ASKED),
        (answer("region_right", "BETA", A.ABSENT, R), DropReason.ABSENT_NOT_ASKED),
        # region outside the node's covers
        (
            answer("region_left", "ALPHA", A.ABSENT, L, from_yes_no=True),
            DropReason.REGION_NOT_COVERED,
        ),
        (answer("region_left", "ALPHA", A.PRESENT_DEFINITE, L), DropReason.REGION_NOT_COVERED),
        # present answer for a concept the region does not ask
        (answer("region_right", "EPSILON", A.PRESENT_DEFINITE, R), DropReason.CONCEPT_NOT_IN_SET),
        # a side the region does not allow
        (answer("region_right", "BETA", A.PRESENT_DEFINITE, L), DropReason.SIDE_NOT_ALLOWED),
        (answer("region_right", "BETA", A.PRESENT_DEFINITE, NA), DropReason.SIDE_NOT_ALLOWED),
        (
            answer("region_right", "ALPHA", A.ABSENT, NA, from_yes_no=True),
            DropReason.SIDE_NOT_ALLOWED,
        ),
    ],
)
def test_unlicensed_answer_is_dropped_and_reported(
    vocab: Vocabulary, bad, reason: DropReason
) -> None:
    good = answer("region_right", "GAMMA", A.PRESENT_PROBABLE, R)
    result = record(vocab, make_state(), ["region_right"], [good, bad])

    assert [e.concept for e in result.state.evidence] == ["GAMMA"]
    assert [(d.answer, d.reason) for d in result.dropped] == [(bad, reason)]


def test_yes_no_answer_may_be_present(vocab: Vocabulary) -> None:
    result = record(
        vocab,
        make_state(),
        ["region_right"],
        [answer("region_right", "ALPHA", A.PRESENT_PROBABLE, R, zone="upper", from_yes_no=True)],
    )

    assert [(e.assertion, e.side) for e in result.state.evidence] == [(A.PRESENT_PROBABLE, R)]


# ---------------------------------------------------------------------------
# sides: findings answers within allowed_sides; yes/no answers on yes_no_side
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("region", "concept", "side", "kept"),
    [
        ("region_left", "GAMMA", L, True),
        ("region_left", "GAMMA", R, False),  # a left-region answer claiming the right side
        ("region_left", "GAMMA", Side.BILATERAL, False),
        ("region_mixed", "GAMMA", Side.BILATERAL, True),
        ("region_mixed", "GAMMA", NA, True),  # n/a: side not specified (0004 amendment)
        ("region_mixed", "DELTA", R, False),  # not one of DELTA's sides
        ("region_none", "EPSILON", NA, True),
        ("region_none", "EPSILON", R, False),
    ],
)
def test_findings_side_must_be_allowed(
    vocab: Vocabulary, region: str, concept: str, side: Side, kept: bool
) -> None:
    result = record(vocab, make_state(), [region], [answer(region, concept, A.INDETERMINATE, side)])

    assert bool(result.state.evidence) is kept
    if not kept:
        assert [d.reason for d in result.dropped] == [DropReason.SIDE_NOT_ALLOWED]


@pytest.mark.parametrize(
    ("region", "concept", "crop_side", "expected"),
    [
        ("region_right", "ALPHA", None, R),  # fixed by the region
        ("region_left", "GAMMA", None, L),
        ("region_mixed", "GAMMA", None, NA),  # not fixed
        ("region_mixed", "GAMMA", L, L),  # fixed by the crop
        ("region_none", "EPSILON", None, NA),
    ],
)
def test_yes_no_side_is_fixed_side_else_na(
    vocab: Vocabulary, region: str, concept: str, crop_side: Side | None, expected: Side
) -> None:
    assert yes_no_side(vocab, region, concept, crop_side=crop_side) is expected


@pytest.mark.parametrize(("side", "kept"), [(NA, True), (R, False), (Side.BILATERAL, False)])
def test_yes_no_answer_side_must_be_yes_no_side(vocab: Vocabulary, side: Side, kept: bool) -> None:
    yes_no = answer("region_mixed", "GAMMA", A.ABSENT, side, from_yes_no=True)
    result = record(vocab, make_state(), ["region_mixed"], [yes_no])

    assert bool(result.state.evidence) is kept


def test_side_crop_restricts_recorded_sides(vocab: Vocabulary) -> None:
    answers = [
        answer("region_mixed", "GAMMA", A.PRESENT_DEFINITE, L),
        answer("region_mixed", "DELTA", A.PRESENT_DEFINITE, Side.BILATERAL),  # not the crop side
        answer("region_mixed", "GAMMA", A.ABSENT, L, from_yes_no=True),
        answer("region_mixed", OTHER_CONCEPT_ID, A.INDETERMINATE, NA, other_text="x"),
    ]
    result = record(vocab, make_state(), ["region_mixed"], answers, crop_side=L)

    assert [(e.concept, e.side) for e in result.state.evidence] == [
        ("GAMMA", L),
        ("GAMMA", L),
        (OTHER_CONCEPT_ID, NA),
    ]
    assert [(d.answer.concept, d.reason) for d in result.dropped] == [
        ("DELTA", DropReason.SIDE_NOT_ALLOWED)
    ]


def test_crop_side_not_allowed_in_region_raises(vocab: Vocabulary) -> None:
    with pytest.raises(ValueError, match="region_left"):
        record(vocab, make_state(), ["region_left"], [], crop_side=R)


def test_question_sets_must_match_covers(vocab: Vocabulary) -> None:
    state = make_state()
    for covers, sets in [
        (["region_right"], qsets(vocab, "region_left")),
        (["region_right", "region_left"], qsets(vocab, "region_right")),
    ]:
        with pytest.raises(ValueError, match="covers"):
            record_region_answer(state, "n", covers, sets, [], "c", input="full", vocab=vocab)


def test_record_unknown_region_in_state_raises_key_error(vocab: Vocabulary) -> None:
    state = make_state({"region_left": RegionState(status=RegionStatus.PENDING)})
    with pytest.raises(KeyError):
        record(vocab, state, ["region_right"], [])


def test_reread_after_failure_sets_assessed(vocab: Vocabulary) -> None:
    """S6: assessed wins on a re-read; re-queried concepts leave not_assessed_concepts."""
    failed = mark_not_assessed(
        make_state(), ["region_right"], qsets(vocab, "region_right"), FailureCode.PARSE_FAIL
    )
    region = record(vocab, failed, ["region_right"], []).state.regions["region_right"]

    assert region.status is RegionStatus.ASSESSED
    assert region.not_assessed_concepts == []
    assert region.queried_concepts == ["ALPHA", "BETA", "GAMMA", "OTHER"]


def test_second_read_adds_to_queried_without_duplicates(vocab: Vocabulary) -> None:
    first = record(vocab, make_state(), ["region_right"], []).state
    second = record(vocab, first, ["region_right"], [], call_id="c2").state

    assert second.regions["region_right"].queried_concepts == ["ALPHA", "BETA", "GAMMA", "OTHER"]


# ---------------------------------------------------------------------------
# mark_not_assessed
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("reason", [FailureCode.PARSE_FAIL, FailureCode.REFUSED])
def test_not_assessed_region_marks_every_question_set_concept(
    vocab: Vocabulary, reason: FailureCode
) -> None:
    state = mark_not_assessed(make_state(), ["region_right"], qsets(vocab, "region_right"), reason)
    region = state.regions["region_right"]

    assert region.status is RegionStatus.NOT_ASSESSED
    assert region.not_assessed_concepts == ["ALPHA", "BETA", "GAMMA", "OTHER"]
    assert region.queried_concepts == []
    assert state.evidence == []
    for concept in region.not_assessed_concepts:
        assert (
            concept_query_status(state, "region_right", concept) is ConceptQueryStatus.NOT_ASSESSED
        )


def test_not_assessed_merged_node_uses_each_regions_own_set(vocab: Vocabulary) -> None:
    covers = ["region_right", "region_mixed"]
    state = mark_not_assessed(make_state(), covers, qsets(vocab, *covers), FailureCode.REFUSED)

    assert state.regions["region_mixed"].not_assessed_concepts == ["GAMMA", "DELTA", "OTHER"]


@pytest.mark.parametrize(
    "reason", [c for c in FailureCode if c not in (FailureCode.PARSE_FAIL, FailureCode.REFUSED)]
)
def test_not_assessed_reason_must_be_parse_fail_or_refused(
    vocab: Vocabulary, reason: FailureCode
) -> None:
    with pytest.raises(ValueError, match="reason"):
        mark_not_assessed(make_state(), ["region_right"], qsets(vocab, "region_right"), reason)


def test_failure_after_success_keeps_assessed_and_explicit_absent(vocab: Vocabulary) -> None:
    """S6: a later failure only adds unqueried concepts; it never deletes an explicit absent."""
    first = record(
        vocab,
        make_state(),
        ["region_right"],
        [answer("region_right", "ALPHA", A.ABSENT, R, from_yes_no=True)],
    ).state
    # a merged node covering region_right and region_mixed then fails
    covers = ["region_right", "region_mixed"]
    after = mark_not_assessed(first, covers, qsets(vocab, *covers), FailureCode.PARSE_FAIL)

    right = after.regions["region_right"]
    assert right.status is RegionStatus.ASSESSED
    assert right.not_assessed_concepts == []  # all of region_right's concepts were queried
    assert after.evidence == first.evidence
    assert after.regions["region_mixed"].status is RegionStatus.NOT_ASSESSED


def test_failure_after_success_adds_only_unqueried_concepts(vocab: Vocabulary) -> None:
    state = make_state(
        {
            "region_right": RegionState(
                status=RegionStatus.ASSESSED, queried_concepts=["ALPHA", "OTHER"]
            )
        }
    )
    after = mark_not_assessed(
        state, ["region_right"], qsets(vocab, "region_right"), FailureCode.REFUSED
    )

    assert after.regions["region_right"].status is RegionStatus.ASSESSED
    assert after.regions["region_right"].not_assessed_concepts == ["BETA", "GAMMA"]


# ---------------------------------------------------------------------------
# writable_negatives (hard rule 3 / R3 provenance)
# ---------------------------------------------------------------------------


def _region(
    status: RegionStatus, queried: list[str], not_assessed: list[str] | None = None
) -> RegionState:
    return RegionState(
        status=status, queried_concepts=queried, not_assessed_concepts=not_assessed or []
    )


ASSESSED, NOT_ASSESSED = RegionStatus.ASSESSED, RegionStatus.NOT_ASSESSED


def test_writable_negatives_are_absent_pertinent_and_queried(vocab: Vocabulary) -> None:
    alpha = entry("e1", "ALPHA", A.ABSENT)
    state = make_state({"region_right": _region(ASSESSED, ["ALPHA", "BETA", "GAMMA"])}, [alpha])

    assert writable_negatives(state, vocab) == [alpha]


def test_writable_negatives_exclude_non_pertinent(vocab: Vocabulary) -> None:
    state = make_state(
        {"region_right": _region(ASSESSED, ["ALPHA", "BETA"])}, [entry("e1", "BETA", A.ABSENT)]
    )

    assert writable_negatives(state, vocab) == []


def test_writable_negatives_exclude_not_queried(vocab: Vocabulary) -> None:
    state = make_state(
        {"region_right": _region(ASSESSED, ["BETA"])}, [entry("e1", "ALPHA", A.ABSENT)]
    )

    assert writable_negatives(state, vocab) == []


def test_writable_negatives_exclude_concept_not_assessed_in_assessed_region(
    vocab: Vocabulary,
) -> None:
    region = _region(ASSESSED, ["ALPHA"], not_assessed=["ALPHA"])
    state = make_state({"region_right": region}, [entry("e1", "ALPHA", A.ABSENT)])

    assert writable_negatives(state, vocab) == []


def test_writable_negatives_exclude_queried_concept_in_not_assessed_region(
    vocab: Vocabulary,
) -> None:
    region = _region(NOT_ASSESSED, ["ALPHA"])
    state = make_state({"region_right": region}, [entry("e1", "ALPHA", A.ABSENT)])

    assert writable_negatives(state, vocab) == []


@pytest.mark.parametrize("assertion", [A.PRESENT_DEFINITE, A.PRESENT_PROBABLE, A.INDETERMINATE])
def test_writable_negatives_exclude_non_absent(vocab: Vocabulary, assertion: Assertion) -> None:
    state = make_state(
        {"region_right": _region(ASSESSED, ["ALPHA"])}, [entry("e1", "ALPHA", assertion)]
    )

    assert writable_negatives(state, vocab) == []


# ---------------------------------------------------------------------------
# R1: no conversion of not_queried / not_assessed into absent
# ---------------------------------------------------------------------------

RIGHT_SET = ["ALPHA", "BETA", "GAMMA", "OTHER"]
QUERY_SETUP = {
    ConceptQueryStatus.QUERIED: {"queried_concepts": RIGHT_SET},
    ConceptQueryStatus.NOT_QUERIED: {"queried_concepts": ["BETA", "GAMMA", "OTHER"]},
    ConceptQueryStatus.NOT_ASSESSED: {
        "queried_concepts": ["BETA", "GAMMA", "OTHER"],
        "not_assessed_concepts": ["ALPHA"],
    },
}
ALPHA_ABSENT = entry("alpha", "ALPHA", A.ABSENT)


def _r1_state(vocab: Vocabulary, status: RegionStatus, query: ConceptQueryStatus) -> State:
    """Every other region read and fully answered; in region_right, ALPHA has the given
    query status and an `absent` entry (which only (assessed, queried) licenses)."""
    regions = {
        r: RegionState(status=ASSESSED, queried_concepts=vocab.question_set(r).finding_concepts)
        for r in ["region_left", "region_mixed", "region_none"]
    }
    regions["region_right"] = RegionState(status=status, **QUERY_SETUP[query])
    evidence = [
        ALPHA_ABSENT,
        entry("gamma", "GAMMA", A.ABSENT),
        entry("l1", "ALPHA", A.ABSENT, side=L, region="region_left"),
        entry("l2", "GAMMA", A.ABSENT, side=L, region="region_left"),
        entry("m1", "GAMMA", A.ABSENT, side=NA, region="region_mixed"),
        entry("n1", "EPSILON", A.ABSENT, side=NA, region="region_none"),
    ]
    return make_state(regions, evidence)


@pytest.mark.integrity
@pytest.mark.parametrize("region_status", list(RegionStatus))
@pytest.mark.parametrize("query_status", list(ConceptQueryStatus))
def test_r1_absent_only_counts_when_queried_in_an_assessed_region(
    vocab: Vocabulary, region_status: RegionStatus, query_status: ConceptQueryStatus
) -> None:
    state = _r1_state(vocab, region_status, query_status)
    before = snapshot(state)
    licensed = (region_status, query_status) == (ASSESSED, ConceptQueryStatus.QUERIED)

    # the writer may state the negative only when ALPHA was queried in an assessed region
    assert (ALPHA_ABSENT in writable_negatives(state, vocab)) is licensed
    # and only then can the study be normal (D5): otherwise the absent is no evidence
    expected = StudyNormal.TRUE if licensed else StudyNormal.UNDETERMINED
    assert derive_study_normal(state, vocab=vocab) is expected
    assert snapshot(state) == before


@pytest.mark.integrity
@pytest.mark.parametrize("region_status", list(RegionStatus))
@pytest.mark.parametrize("query_status", list(ConceptQueryStatus))
def test_r1_no_function_creates_an_unlicensed_absent(
    vocab: Vocabulary, region_status: RegionStatus, query_status: ConceptQueryStatus
) -> None:
    state = _r1_state(vocab, region_status, query_status)
    unlicensed = [
        # findings-list absent for an asked pertinent concept: no explicit question
        ("region_right", answer("region_right", "ALPHA", A.ABSENT, R)),
        # yes/no absent for a concept the region does not ask
        ("region_mixed", answer("region_mixed", "ALPHA", A.ABSENT, NA, from_yes_no=True)),
        # yes/no absent for an asked concept without a yes/no question (not pertinent)
        ("region_right", answer("region_right", "BETA", A.ABSENT, R, from_yes_no=True)),
    ]
    outputs = [record(vocab, state, [region], [a]).state for region, a in unlicensed]
    outputs.append(
        mark_not_assessed(
            state, ["region_right"], qsets(vocab, "region_right"), FailureCode.PARSE_FAIL
        )
    )
    outputs.append(merge_bilateral(state, vocab=vocab))

    for after in outputs:
        assert [e for e in after.evidence if e.assertion is A.ABSENT] == [
            e for e in state.evidence if e.assertion is A.ABSENT
        ]


# ---------------------------------------------------------------------------
# R2: OTHER is never absent
# ---------------------------------------------------------------------------


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("from_yes_no", "reason"),
    [(False, DropReason.ABSENT_NOT_ASKED), (True, DropReason.CONCEPT_NOT_IN_SET)],
)
def test_r2_other_absent_answer_is_dropped(
    vocab: Vocabulary, from_yes_no: bool, reason: DropReason
) -> None:
    other = answer(
        "region_right", OTHER_CONCEPT_ID, A.ABSENT, NA, other_text="small", from_yes_no=from_yes_no
    )
    result = record(vocab, make_state(), ["region_right"], [other])

    assert result.state.evidence == []
    assert [(d.answer, d.reason) for d in result.dropped] == [(other, reason)]


def test_other_present_answer_is_recorded_with_text(vocab: Vocabulary) -> None:
    other = answer("region_right", OTHER_CONCEPT_ID, A.PRESENT_PROBABLE, NA, other_text="small")
    (recorded,) = record(vocab, make_state(), ["region_right"], [other]).state.evidence

    assert (recorded.concept, recorded.other_text) == (OTHER_CONCEPT_ID, "small")


# ---------------------------------------------------------------------------
# no mutation
# ---------------------------------------------------------------------------


def test_record_and_mark_leave_input_unchanged(vocab: Vocabulary) -> None:
    state = make_state(evidence=[entry("e1", "ALPHA", A.INDETERMINATE)])
    before = snapshot(state)

    record(
        vocab,
        state,
        ["region_right"],
        [answer("region_right", "ALPHA", A.PRESENT_DEFINITE, R, zone="upper")],
    )
    mark_not_assessed(state, ["region_left"], qsets(vocab, "region_left"), FailureCode.REFUSED)
    writable_negatives(state, vocab)
    concept_query_status(state, "region_right", "ALPHA")

    assert snapshot(state) == before
