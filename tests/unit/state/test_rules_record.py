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
    concept_query_status,
    mark_not_assessed,
    merge_bilateral,
    record_region_answer,
    writable_negatives,
)
from chestxpg.vocab import Vocabulary
from tests.unit.state.conftest import answer, entry, make_state, qsets, snapshot

A = Assertion


def _record(vocab: Vocabulary, state: State, covers: list[str], answers: list, call_id="c1"):
    return record_region_answer(
        state, "node_1", covers, qsets(vocab, *covers), answers, call_id, input="full"
    )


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
        answer("region_right", "ALPHA", A.PRESENT_DEFINITE, zone="upper"),
        answer("region_right", "GAMMA", A.ABSENT, from_yes_no=True),
    ]
    result = _record(vocab, make_state(), ["region_right"], answers, call_id="call-7")

    assert result.dropped == []
    alpha, gamma = result.state.evidence
    assert (alpha.concept, alpha.assertion, alpha.zone) == ("ALPHA", A.PRESENT_DEFINITE, "upper")
    assert (gamma.concept, gamma.assertion) == ("GAMMA", A.ABSENT)
    for e in result.state.evidence:
        assert (e.region, e.source_node, e.input, e.call_id) == (
            "region_right",
            "node_1",
            "full",
            "call-7",
        )
        assert e.derived_from == []
        assert "call-7" in e.entry_id
    assert alpha.entry_id != gamma.entry_id


def test_record_sets_region_assessed_and_queried(vocab: Vocabulary) -> None:
    result = _record(vocab, make_state(), ["region_right"], [])
    region = result.state.regions["region_right"]

    assert region.status is RegionStatus.ASSESSED
    assert region.queried_concepts == vocab.question_set("region_right").finding_concepts
    assert result.state.regions["region_left"].status is RegionStatus.PENDING


def test_merged_node_records_each_regions_own_question_set(vocab: Vocabulary) -> None:
    """queried_concepts for r = r's own set, not the union (pleura never 'queried' a lung
    concept)."""
    result = _record(vocab, make_state(), ["region_right", "region_mixed"], [])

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
        answer("region_right", "ALPHA", A.ABSENT, from_yes_no=True),  # ALPHA asked in right
        answer("region_mixed", "GAMMA", A.ABSENT, from_yes_no=True),  # GAMMA asked in mixed
        answer("region_mixed", "ALPHA", A.ABSENT, from_yes_no=True),  # mixed does not ask ALPHA
    ]
    result = _record(vocab, make_state(), ["region_right", "region_mixed"], answers)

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
            answer("region_right", "DELTA", A.ABSENT, from_yes_no=True),
            DropReason.CONCEPT_NOT_IN_SET,
        ),
        (answer("region_right", "DELTA", A.ABSENT), DropReason.CONCEPT_NOT_IN_SET),
        # yes/no answer for an asked concept that has no yes/no question (not pertinent)
        (answer("region_right", "BETA", A.ABSENT, from_yes_no=True), DropReason.CONCEPT_NOT_IN_SET),
        # absent from the findings list: no explicit question was asked
        (answer("region_right", "ALPHA", A.ABSENT), DropReason.ABSENT_NOT_ASKED),
        (answer("region_right", "BETA", A.ABSENT), DropReason.ABSENT_NOT_ASKED),
        # region outside the node's covers
        (answer("region_left", "ALPHA", A.ABSENT, from_yes_no=True), DropReason.REGION_NOT_COVERED),
        (answer("region_left", "ALPHA", A.PRESENT_DEFINITE), DropReason.REGION_NOT_COVERED),
        # present answer for a concept the region does not ask
        (answer("region_right", "EPSILON", A.PRESENT_DEFINITE), DropReason.CONCEPT_NOT_IN_SET),
    ],
)
def test_unlicensed_answer_is_dropped_and_reported(
    vocab: Vocabulary, bad, reason: DropReason
) -> None:
    good = answer("region_right", "GAMMA", A.PRESENT_PROBABLE)
    result = _record(vocab, make_state(), ["region_right"], [good, bad])

    assert [e.concept for e in result.state.evidence] == ["GAMMA"]
    assert [(d.answer, d.reason) for d in result.dropped] == [(bad, reason)]


def test_yes_no_answer_may_be_present(vocab: Vocabulary) -> None:
    result = _record(
        vocab,
        make_state(),
        ["region_right"],
        [answer("region_right", "ALPHA", A.PRESENT_PROBABLE, zone="upper", from_yes_no=True)],
    )

    assert [e.assertion for e in result.state.evidence] == [A.PRESENT_PROBABLE]


def test_question_sets_must_match_covers(vocab: Vocabulary) -> None:
    state = make_state()
    with pytest.raises(ValueError, match="covers"):
        record_region_answer(
            state, "n", ["region_right"], qsets(vocab, "region_left"), [], "c", input="full"
        )
    with pytest.raises(ValueError, match="covers"):
        record_region_answer(
            state,
            "n",
            ["region_right", "region_left"],
            qsets(vocab, "region_right"),
            [],
            "c",
            input="full",
        )


def test_record_unknown_region_in_state_raises_key_error(vocab: Vocabulary) -> None:
    state = make_state({"region_left": RegionState(status=RegionStatus.PENDING)})
    with pytest.raises(KeyError):
        _record(vocab, state, ["region_right"], [])


def test_reread_after_failure_sets_assessed(vocab: Vocabulary) -> None:
    """S6: assessed wins on a re-read; re-queried concepts leave not_assessed_concepts."""
    failed = mark_not_assessed(
        make_state(), ["region_right"], qsets(vocab, "region_right"), FailureCode.PARSE_FAIL
    )
    result = _record(vocab, failed, ["region_right"], [])
    region = result.state.regions["region_right"]

    assert region.status is RegionStatus.ASSESSED
    assert region.not_assessed_concepts == []
    assert region.queried_concepts == vocab.question_set("region_right").finding_concepts


def test_second_read_adds_to_queried_without_duplicates(vocab: Vocabulary) -> None:
    first = _record(vocab, make_state(), ["region_right"], []).state
    second = _record(vocab, first, ["region_right"], [], call_id="c2").state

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
    assert region.not_assessed_concepts == vocab.question_set("region_right").finding_concepts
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
    first = _record(
        vocab,
        make_state(),
        ["region_right"],
        [answer("region_right", "ALPHA", A.ABSENT, from_yes_no=True)],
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


def _assessed(queried: list[str], not_assessed: list[str] | None = None) -> RegionState:
    return RegionState(
        status=RegionStatus.ASSESSED,
        queried_concepts=queried,
        not_assessed_concepts=not_assessed or [],
    )


def test_writable_negatives_are_absent_pertinent_and_queried(vocab: Vocabulary) -> None:
    alpha = entry("e1", "ALPHA", A.ABSENT)
    state = make_state({"region_right": _assessed(["ALPHA", "BETA", "GAMMA"])}, [alpha])

    assert writable_negatives(state, vocab) == [alpha]


def test_writable_negatives_exclude_non_pertinent(vocab: Vocabulary) -> None:
    state = make_state(
        {"region_right": _assessed(["ALPHA", "BETA"])}, [entry("e1", "BETA", A.ABSENT)]
    )

    assert writable_negatives(state, vocab) == []


def test_writable_negatives_exclude_not_queried(vocab: Vocabulary) -> None:
    state = make_state({"region_right": _assessed(["BETA"])}, [entry("e1", "ALPHA", A.ABSENT)])

    assert writable_negatives(state, vocab) == []


def test_writable_negatives_exclude_not_assessed(vocab: Vocabulary) -> None:
    region = RegionState(status=RegionStatus.NOT_ASSESSED, not_assessed_concepts=["ALPHA"])
    state = make_state({"region_right": region}, [entry("e1", "ALPHA", A.ABSENT)])

    assert writable_negatives(state, vocab) == []


@pytest.mark.parametrize("assertion", [A.PRESENT_DEFINITE, A.PRESENT_PROBABLE, A.INDETERMINATE])
def test_writable_negatives_exclude_non_absent(vocab: Vocabulary, assertion: Assertion) -> None:
    state = make_state({"region_right": _assessed(["ALPHA"])}, [entry("e1", "ALPHA", assertion)])

    assert writable_negatives(state, vocab) == []


# ---------------------------------------------------------------------------
# R1: no conversion of not_queried / not_assessed into absent
# ---------------------------------------------------------------------------

QUERY_SETUP = {
    ConceptQueryStatus.QUERIED: {"queried_concepts": ["ALPHA"]},
    ConceptQueryStatus.NOT_QUERIED: {},
    ConceptQueryStatus.NOT_ASSESSED: {"not_assessed_concepts": ["ALPHA"]},
}


def _r1_state(region_status: RegionStatus, query_status: ConceptQueryStatus) -> State:
    regions = {r: RegionState(status=RegionStatus.PENDING) for r in ["region_left", "region_mixed"]}
    regions["region_right"] = RegionState(status=region_status, **QUERY_SETUP[query_status])
    # a non-absent ALPHA entry that a faulty rule could turn into `absent`
    evidence = [
        entry("e1", "ALPHA", A.INDETERMINATE),
        entry("e2", "ALPHA", A.PRESENT_PROBABLE, side=Side.LEFT, region="region_left"),
    ]
    return make_state(regions, evidence)


def _assert_r1(before: State, after: State) -> None:
    old = {e.entry_id: e for e in before.evidence}
    for e in after.evidence:
        if e.entry_id in old:
            # an existing entry is never changed into absent
            assert e.assertion is old[e.entry_id].assertion or e.assertion is not A.ABSENT
        if e.assertion is A.ABSENT and e.entry_id not in old:
            assert concept_query_status(after, e.region, e.concept) is ConceptQueryStatus.QUERIED
            assert after.regions[e.region].status is RegionStatus.ASSESSED


@pytest.mark.integrity
@pytest.mark.parametrize("region_status", list(RegionStatus))
@pytest.mark.parametrize("query_status", list(ConceptQueryStatus))
def test_r1_no_function_yields_absent_for_unqueried_or_not_assessed(
    vocab: Vocabulary, region_status: RegionStatus, query_status: ConceptQueryStatus
) -> None:
    state = _r1_state(region_status, query_status)
    before = snapshot(state)
    absent_alpha = [
        answer("region_mixed", "ALPHA", A.ABSENT, from_yes_no=True),  # not in mixed's set
        answer("region_mixed", "ALPHA", A.ABSENT),
    ]

    outputs = [
        _record(vocab, state, ["region_mixed"], absent_alpha).state,
        _record(vocab, state, ["region_right"], [answer("region_right", "ALPHA", A.ABSENT)]).state,
        mark_not_assessed(
            state, ["region_right"], qsets(vocab, "region_right"), FailureCode.PARSE_FAIL
        ),
        merge_bilateral(state),
    ]
    for after in outputs:
        _assert_r1(state, after)
        assert not [
            e
            for e in after.evidence
            if e.concept == "ALPHA" and e.assertion is A.ABSENT and e.region == "region_mixed"
        ]
    for negative in writable_negatives(state, vocab):
        assert concept_query_status(state, negative.region, negative.concept) is (
            ConceptQueryStatus.QUERIED
        )
    assert snapshot(state) == before


# ---------------------------------------------------------------------------
# R2: OTHER is never absent
# ---------------------------------------------------------------------------


@pytest.mark.integrity
@pytest.mark.parametrize("from_yes_no", [False, True])
def test_r2_other_absent_answer_is_dropped(vocab: Vocabulary, from_yes_no: bool) -> None:
    other = answer(
        "region_right", OTHER_CONCEPT_ID, A.ABSENT, other_text="small", from_yes_no=from_yes_no
    )
    result = _record(vocab, make_state(), ["region_right"], [other])

    assert result.state.evidence == []
    assert [d.answer for d in result.dropped] == [other]


def test_other_present_answer_is_recorded_with_text(vocab: Vocabulary) -> None:
    other = answer("region_right", OTHER_CONCEPT_ID, A.PRESENT_PROBABLE, other_text="small")
    (recorded,) = _record(vocab, make_state(), ["region_right"], [other]).state.evidence

    assert (recorded.concept, recorded.other_text) == (OTHER_CONCEPT_ID, "small")


# ---------------------------------------------------------------------------
# no mutation
# ---------------------------------------------------------------------------


def test_record_and_mark_leave_input_unchanged(vocab: Vocabulary) -> None:
    state = make_state(evidence=[entry("e1", "ALPHA", A.INDETERMINATE)])
    before = snapshot(state)

    _record(
        vocab,
        state,
        ["region_right"],
        [answer("region_right", "ALPHA", A.PRESENT_DEFINITE, zone="upper")],
    )
    mark_not_assessed(state, ["region_left"], qsets(vocab, "region_left"), FailureCode.REFUSED)
    writable_negatives(state, vocab)
    concept_query_status(state, "region_right", "ALPHA")

    assert snapshot(state) == before
