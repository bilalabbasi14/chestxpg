"""Bilateral merge (R6, §4.5 hard rule 5) and study_normal derivation (D5, §4.5 rule 4).

Decisions S1-S4 and S6 of decision 0005.
"""

import pytest

from chestxpg.enums import Assertion, FailureCode, RegionStatus, Side, Zone
from chestxpg.state import (
    OTHER_CONCEPT_ID,
    RegionState,
    State,
    StudyNormal,
    Support,
    SupportSource,
    derive_study_normal,
    mark_not_assessed,
    merge_bilateral,
    record_region_answer,
    unanswered_pertinent_negatives,
)
from chestxpg.vocab import Vocabulary
from tests.unit.state.conftest import REGIONS, answer, entry, make_state, qsets, snapshot

A = Assertion


def _right(entry_id: str = "r1", assertion: Assertion = A.PRESENT_DEFINITE, **kw):
    fields = {"side": Side.RIGHT, "region": "region_right", "source_node": "assess_right"}
    fields.update(kw)
    return entry(entry_id, "GAMMA", assertion, **fields)


def _left(entry_id: str = "l1", assertion: Assertion = A.PRESENT_DEFINITE, **kw):
    fields = {"side": Side.LEFT, "region": "region_left", "source_node": "assess_left"}
    fields.update(kw)
    return entry(entry_id, "GAMMA", assertion, **fields)


def _merged(state):
    return [e for e in state.evidence if e.derived_from]


# ---------------------------------------------------------------------------
# R6 bilateral merge
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_right_and_left_present_merge_into_one_traceable_bilateral_entry() -> None:
    right, left = _right(), _left()
    after = merge_bilateral(make_state(evidence=[right, left]))

    (merged,) = _merged(after)
    assert after.evidence[:2] == [right, left]  # sources kept
    assert merged.side is Side.BILATERAL
    assert merged.concept == "GAMMA"
    assert merged.assertion is A.PRESENT_DEFINITE
    assert merged.derived_from == ["r1", "l1"]
    assert merged.call_id is None
    assert merged.entry_id == "merge:r1+l1"


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("right", "left"),
    [
        (A.PRESENT_DEFINITE, A.PRESENT_PROBABLE),
        (A.PRESENT_PROBABLE, A.PRESENT_DEFINITE),
        (A.PRESENT_PROBABLE, A.PRESENT_PROBABLE),
    ],
)
def test_merged_assertion_is_the_less_certain(right: Assertion, left: Assertion) -> None:
    """S1: definite + probable -> probable."""
    after = merge_bilateral(make_state(evidence=[_right(assertion=right), _left(assertion=left)]))

    (merged,) = _merged(after)
    assert merged.assertion is A.PRESENT_PROBABLE


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("right", "left"),
    [
        (A.INDETERMINATE, A.PRESENT_DEFINITE),
        (A.PRESENT_DEFINITE, A.INDETERMINATE),
        (A.ABSENT, A.PRESENT_DEFINITE),
        (A.ABSENT, A.ABSENT),
        (A.INDETERMINATE, A.INDETERMINATE),
    ],
)
def test_non_present_entries_are_never_merged(right: Assertion, left: Assertion) -> None:
    state = make_state(evidence=[_right(assertion=right), _left(assertion=left)])

    assert merge_bilateral(state).evidence == state.evidence


def test_pairing_is_by_side_not_region() -> None:
    """Pleura split by side crops: both sources in one region still merge."""
    right = _right(region="region_mixed", source_node="assess_mixed_r", input="crop:right")
    left = _left(region="region_mixed", source_node="assess_mixed_l", input="crop:left")
    (merged,) = _merged(merge_bilateral(make_state(evidence=[right, left])))

    assert merged.region == "region_mixed"


def test_same_region_on_one_side_is_not_a_pair() -> None:
    state = make_state(evidence=[_right("r1"), _right("r2", region="region_left")])

    assert merge_bilateral(state).evidence == state.evidence


@pytest.mark.parametrize(
    "evidence",
    [
        [_right()],  # one side only
        [_left()],
        [_right("r1"), _right("r2"), _left()],  # two right entries
        [_right(), _left("l1"), _left("l2")],  # two left entries
        [_right(), _left(), _right("b1", side=Side.BILATERAL)],  # bilateral already exists
        [_right(), _left(), _right("b1", A.INDETERMINATE, side=Side.BILATERAL)],
    ],
)
def test_ambiguous_pairs_stay_unmerged(evidence: list) -> None:
    """S4: exactly one right and one left present_*, and no bilateral entry."""
    state = make_state(evidence=evidence)

    assert merge_bilateral(state).evidence == state.evidence


@pytest.mark.parametrize("side", [Side.MIDLINE, Side.NA])
def test_other_sides_do_not_pair(side: Side) -> None:
    state = make_state(evidence=[_right(), _left("l1", side=side)])

    assert merge_bilateral(state).evidence == state.evidence


def test_merge_is_idempotent() -> None:
    once = merge_bilateral(make_state(evidence=[_right(), _left()]))
    twice = merge_bilateral(once)

    assert twice.evidence == once.evidence


def test_concepts_are_merged_independently() -> None:
    evidence = [
        _right(),
        _left(),
        entry("r9", "ALPHA", A.PRESENT_DEFINITE, side=Side.RIGHT),
        entry("l9", "ALPHA", A.PRESENT_PROBABLE, side=Side.LEFT, region="region_left"),
        entry("x9", "BETA", A.PRESENT_DEFINITE, side=Side.RIGHT),
    ]
    merged = _merged(merge_bilateral(make_state(evidence=evidence)))

    assert sorted((m.concept, m.assertion) for m in merged) == [
        ("ALPHA", A.PRESENT_PROBABLE),
        ("GAMMA", A.PRESENT_DEFINITE),
    ]


def test_other_entries_are_never_merged() -> None:
    """OTHER is free text: two OTHER entries are not 'the same concept' (decision 0005)."""
    right = entry("r1", OTHER_CONCEPT_ID, A.PRESENT_DEFINITE, other_text="small")
    left = entry(
        "l1",
        OTHER_CONCEPT_ID,
        A.PRESENT_DEFINITE,
        other_text="small",
        side=Side.LEFT,
        region="region_left",
    )
    state = make_state(evidence=[right, left])

    assert merge_bilateral(state).evidence == state.evidence


# ---------------------------------------------------------------------------
# merged-entry fields (S3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("right_zone", "left_zone", "expected"),
    [
        (Zone.UPPER, Zone.UPPER, Zone.UPPER),
        (Zone.UPPER, Zone.LOWER, Zone.NA),
        (Zone.NA, Zone.NA, Zone.NA),
    ],
)
def test_merged_zone_kept_if_equal_else_na(
    right_zone: Zone, left_zone: Zone, expected: Zone
) -> None:
    after = merge_bilateral(make_state(evidence=[_right(zone=right_zone), _left(zone=left_zone)]))

    (merged,) = _merged(after)
    assert merged.zone is expected


@pytest.mark.parametrize(
    ("right_sev", "left_sev", "expected"),
    [("n/a", "n/a", "n/a"), ("mild", "mild", "mild"), ("mild", "moderate", "n/a")],
)
def test_merged_severity_kept_if_equal_else_na(
    right_sev: str, left_sev: str, expected: str
) -> None:
    after = merge_bilateral(
        make_state(evidence=[_right(severity=right_sev), _left(severity=left_sev)])
    )

    (merged,) = _merged(after)
    assert merged.severity == expected


def test_merged_region_is_the_right_side_sources_region() -> None:
    """S3: never used for attribution, which goes through derived_from (§7.2, D10)."""
    for evidence in ([_right(), _left()], [_left(), _right()]):
        (merged,) = _merged(merge_bilateral(make_state(evidence=evidence)))
        assert merged.region == "region_right"


def test_merged_source_node_and_input_shared_or_joined() -> None:
    (joined,) = _merged(
        merge_bilateral(make_state(evidence=[_right(input="crop:right"), _left(input="crop:left")]))
    )
    (shared,) = _merged(
        merge_bilateral(
            make_state(
                evidence=[_right(source_node="assess_lungs"), _left(source_node="assess_lungs")]
            )
        )
    )

    assert (joined.source_node, joined.input) == (
        "assess_right+assess_left",
        "crop:right+crop:left",
    )
    assert (shared.source_node, shared.input) == ("assess_lungs", "full")


def test_merged_support_is_both_sources_support() -> None:
    s1 = Support(source=SupportSource.VLM_FULL, agrees=True)
    s2 = Support(source=SupportSource.CLASSIFIER, agrees=False)
    (merged,) = _merged(
        merge_bilateral(make_state(evidence=[_right(support=[s1]), _left(support=[s2])]))
    )

    assert merged.support == [s1, s2]


def test_merge_leaves_input_unchanged() -> None:
    state = make_state(evidence=[_right(), _left()])
    before = snapshot(state)

    merge_bilateral(state)

    assert snapshot(state) == before


# ---------------------------------------------------------------------------
# D5 study_normal
# ---------------------------------------------------------------------------


def _regions(**statuses: RegionStatus) -> dict[str, RegionState]:
    return {r: RegionState(status=statuses.get(r, RegionStatus.ASSESSED)) for r in REGIONS}


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("statuses", "assertions", "expected"),
    [
        ({}, [], StudyNormal.TRUE),
        ({}, [A.ABSENT, A.ABSENT], StudyNormal.TRUE),
        ({}, [A.PRESENT_DEFINITE], StudyNormal.FALSE),
        ({}, [A.PRESENT_PROBABLE], StudyNormal.FALSE),
        ({}, [A.INDETERMINATE], StudyNormal.FALSE),
        ({}, [A.ABSENT, A.INDETERMINATE], StudyNormal.FALSE),
        ({"region_none": RegionStatus.NOT_ASSESSED}, [], StudyNormal.UNDETERMINED),
        ({"region_none": RegionStatus.NOT_ASSESSED}, [A.ABSENT], StudyNormal.UNDETERMINED),
        # S2: a known finding makes the study not normal even with a region not_assessed
        ({"region_none": RegionStatus.NOT_ASSESSED}, [A.PRESENT_DEFINITE], StudyNormal.FALSE),
        ({"region_none": RegionStatus.NOT_ASSESSED}, [A.INDETERMINATE], StudyNormal.FALSE),
        # S6: a region still pending -> undetermined (a known finding still gives false)
        ({"region_none": RegionStatus.PENDING}, [], StudyNormal.UNDETERMINED),
        ({"region_none": RegionStatus.PENDING}, [A.ABSENT], StudyNormal.UNDETERMINED),
        ({"region_none": RegionStatus.PENDING}, [A.PRESENT_DEFINITE], StudyNormal.FALSE),
    ],
)
def test_study_normal_d5(
    statuses: dict[str, RegionStatus], assertions: list[Assertion], expected: StudyNormal
) -> None:
    evidence = [entry(f"e{i}", "ALPHA", a) for i, a in enumerate(assertions)]
    state = make_state(_regions(**statuses), evidence)

    assert derive_study_normal(state) is expected


@pytest.mark.integrity
def test_present_other_entry_makes_study_not_normal() -> None:
    other = entry("o1", OTHER_CONCEPT_ID, A.PRESENT_PROBABLE, other_text="small")

    assert derive_study_normal(make_state(_regions(), [other])) is StudyNormal.FALSE


# ---------------------------------------------------------------------------
# unanswered pertinent-negative questions (0005 amendment)
# ---------------------------------------------------------------------------

# every pertinent-negative question of the fixture, per region
PN_QUESTIONS = {
    "region_right": ["ALPHA", "GAMMA"],
    "region_left": ["ALPHA", "GAMMA"],
    "region_mixed": ["GAMMA"],
    "region_none": ["EPSILON"],
}


def _read_all(vocab: Vocabulary, skip: frozenset[tuple[str, str]] = frozenset()) -> State:
    """Every region read; each pertinent-negative question answered absent unless skipped."""
    state = make_state()
    for region, concepts in PN_QUESTIONS.items():
        answers = [
            answer(region, c, A.ABSENT, from_yes_no=True)
            for c in concepts
            if (region, c) not in skip
        ]
        state = record_region_answer(
            state,
            f"n_{region}",
            [region],
            qsets(vocab, region),
            answers,
            f"c_{region}",
            input="full",
        ).state
    return state


def test_no_unanswered_when_every_question_answered(vocab: Vocabulary) -> None:
    assert unanswered_pertinent_negatives(_read_all(vocab), vocab) == {}


def test_unanswered_questions_listed_per_region(vocab: Vocabulary) -> None:
    state = _read_all(vocab, skip={("region_right", "GAMMA"), ("region_none", "EPSILON")})

    assert unanswered_pertinent_negatives(state, vocab) == {
        "region_right": ["GAMMA"],
        "region_none": ["EPSILON"],
    }


def test_findings_entry_answers_the_question(vocab: Vocabulary) -> None:
    state = _read_all(vocab, skip={("region_right", "GAMMA")})
    state = record_region_answer(
        state,
        "n2",
        ["region_right"],
        qsets(vocab, "region_right"),
        [answer("region_right", "GAMMA", A.PRESENT_PROBABLE)],
        "c2",
        input="full",
    ).state

    assert unanswered_pertinent_negatives(state, vocab) == {}


def test_unread_and_not_assessed_regions_are_not_listed(vocab: Vocabulary) -> None:
    state = make_state()
    state = mark_not_assessed(
        state, ["region_right"], qsets(vocab, "region_right"), FailureCode.PARSE_FAIL
    )

    assert unanswered_pertinent_negatives(state, vocab) == {}


def test_non_pertinent_concepts_are_never_listed(vocab: Vocabulary) -> None:
    unanswered = unanswered_pertinent_negatives(
        _read_all(vocab, skip={("region_right", "ALPHA")}), vocab
    )

    assert unanswered == {"region_right": ["ALPHA"]}  # BETA (asked, not pertinent) absent


@pytest.mark.integrity
def test_study_normal_true_only_when_every_negative_question_answered(vocab: Vocabulary) -> None:
    assert derive_study_normal(_read_all(vocab), vocab=vocab) is StudyNormal.TRUE


@pytest.mark.integrity
def test_unanswered_negative_question_gives_undetermined(vocab: Vocabulary) -> None:
    """An empty reply must not make the study normal (hollow-coverage threat, spec §16)."""
    state = _read_all(vocab, skip={("region_mixed", "GAMMA")})

    assert derive_study_normal(state, vocab=vocab) is StudyNormal.UNDETERMINED


@pytest.mark.integrity
def test_known_finding_beats_unanswered_question(vocab: Vocabulary) -> None:
    state = _read_all(vocab, skip={("region_mixed", "GAMMA")})
    state = record_region_answer(
        state,
        "n2",
        ["region_none"],
        qsets(vocab, "region_none"),
        [answer("region_none", "EPSILON", A.PRESENT_DEFINITE, side="n/a")],
        "c2",
        input="full",
    ).state

    assert derive_study_normal(state, vocab=vocab) is StudyNormal.FALSE


def test_without_vocab_unanswered_questions_are_not_checked(vocab: Vocabulary) -> None:
    state = _read_all(vocab, skip={("region_mixed", "GAMMA")})

    assert derive_study_normal(state) is StudyNormal.TRUE
