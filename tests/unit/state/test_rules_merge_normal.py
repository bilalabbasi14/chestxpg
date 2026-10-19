"""Bilateral merge (R6, §4.5 hard rule 5) and study_normal derivation (D5, §4.5 rule 4).

Decisions S1-S4 and S6 of decision 0005 and its amendments.
"""

import pytest
import yaml

from chestxpg.enums import Assertion, FailureCode, RegionStatus, Side, Zone
from chestxpg.state import (
    OTHER_CONCEPT_ID,
    State,
    StudyNormal,
    Support,
    SupportSource,
    derive_study_normal,
    mark_not_assessed,
    merge_bilateral,
    unanswered_pertinent_negatives,
)
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import SPEC_VOCAB_PATH
from tests.unit.state.conftest import (
    VOCAB_PATH,
    answer,
    entry,
    make_state,
    qsets,
    read_all,
    record,
    snapshot,
)

A = Assertion


def _right(entry_id: str = "r1", assertion: Assertion = A.PRESENT_DEFINITE, **kw):
    fields = {"side": Side.RIGHT, "region": "region_right", "source_node": "assess_right"}
    fields.update(kw)
    return entry(entry_id, "GAMMA", assertion, **fields)


def _left(entry_id: str = "l1", assertion: Assertion = A.PRESENT_DEFINITE, **kw):
    fields = {"side": Side.LEFT, "region": "region_left", "source_node": "assess_left"}
    fields.update(kw)
    return entry(entry_id, "GAMMA", assertion, **fields)


def _merged(state: State):
    return [e for e in state.evidence if e.derived_from]


def _merge(vocab: Vocabulary, evidence: list) -> State:
    return merge_bilateral(make_state(evidence=evidence), vocab=vocab)


# ---------------------------------------------------------------------------
# R6 bilateral merge
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_right_and_left_present_merge_into_one_traceable_bilateral_entry(
    vocab: Vocabulary,
) -> None:
    right, left = _right(), _left()
    after = _merge(vocab, [right, left])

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
def test_merged_assertion_is_the_less_certain(
    vocab: Vocabulary, right: Assertion, left: Assertion
) -> None:
    """S1: definite + probable -> probable."""
    (merged,) = _merged(_merge(vocab, [_right(assertion=right), _left(assertion=left)]))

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
def test_non_present_entries_are_never_merged(
    vocab: Vocabulary, right: Assertion, left: Assertion
) -> None:
    evidence = [_right(assertion=right), _left(assertion=left)]

    assert _merge(vocab, evidence).evidence == evidence


@pytest.mark.integrity
@pytest.mark.parametrize(
    "evidence",
    [
        # both sources in a region whose side is not fixed (e.g. pleura on side crops,
        # bones, devices): not merged until an entry can record its crop side (0005 S4)
        [
            _right(region="region_mixed", input="crop:right"),
            _left(region="region_mixed", input="crop:left"),
        ],
        [_right(region="region_mixed"), _left(region="region_mixed")],
        # one fixed-side source is not enough
        [_right(), _left(region="region_mixed")],
    ],
)
def test_entries_whose_side_was_not_fixed_by_the_read_are_not_merged(
    vocab: Vocabulary, evidence: list
) -> None:
    assert _merge(vocab, evidence).evidence == evidence


@pytest.mark.integrity
def test_merge_scope_on_spec_vocabulary() -> None:
    """Review blocker: R6 covers lung (and pleural-side) nodes only. Right + left FRACTURE
    or SUPPORT_DEVICE are two findings, not one bilateral one."""
    spec = load_vocabulary(SPEC_VOCAB_PATH)

    def pair(concept: str, right_region: str, left_region: str) -> list:
        return [
            entry("r", concept, A.PRESENT_DEFINITE, side=Side.RIGHT, region=right_region),
            entry("l", concept, A.PRESENT_DEFINITE, side=Side.LEFT, region=left_region),
        ]

    for concept, region in [
        ("FRACTURE", "bones_soft_tissue"),
        ("SUPPORT_DEVICE", "devices"),
        ("PLEURAL_EFFUSION", "pleura"),
    ]:
        evidence = pair(concept, region, region)
        assert merge_bilateral(make_state(evidence=evidence), vocab=spec).evidence == evidence

    (merged,) = _merged(
        merge_bilateral(
            make_state(evidence=pair("LUNG_OPACITY", "lung_right", "lung_left")), vocab=spec
        )
    )
    assert (merged.concept, merged.side) == ("LUNG_OPACITY", Side.BILATERAL)


def _renamed_vocab(names: dict[str, str]) -> Vocabulary:
    """The fixture vocabulary with regions renamed (names say nothing about sides)."""
    data = yaml.safe_load(VOCAB_PATH.read_text(encoding="utf-8"))
    data["regions"] = {names.get(r, r): spec for r, spec in data["regions"].items()}
    for c in data["concepts"]:
        if c.get("owner_region") in names:
            c["owner_region"] = names[c["owner_region"]]
        c["secondary_regions"] = [names.get(r, r) for r in c.get("secondary_regions", [])]
    return Vocabulary(data)


def test_pairing_uses_side_never_region_names() -> None:
    renamed = _renamed_vocab({"region_right": "east", "region_left": "west"})
    evidence = [
        entry("r1", "GAMMA", A.PRESENT_DEFINITE, side=Side.RIGHT, region="east"),
        entry("l1", "GAMMA", A.PRESENT_DEFINITE, side=Side.LEFT, region="west"),
    ]
    (merged,) = _merged(merge_bilateral(make_state(evidence=evidence), vocab=renamed))

    assert (merged.derived_from, merged.region) == (["r1", "l1"], "east")


def test_side_not_matching_its_region_is_not_merged(vocab: Vocabulary) -> None:
    """A left-region entry claiming the right side never forms a pair."""
    evidence = [_right("r1"), _right("r2", region="region_left"), _left()]

    assert _merge(vocab, evidence).evidence == evidence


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
def test_ambiguous_pairs_stay_unmerged(vocab: Vocabulary, evidence: list) -> None:
    """S4: exactly one right and one left present_*, and no bilateral entry."""
    assert _merge(vocab, evidence).evidence == evidence


@pytest.mark.parametrize("side", [Side.MIDLINE, Side.NA])
def test_other_sides_do_not_pair(vocab: Vocabulary, side: Side) -> None:
    evidence = [_right(), _left("l1", side=side)]

    assert _merge(vocab, evidence).evidence == evidence


def test_merge_is_idempotent(vocab: Vocabulary) -> None:
    once = _merge(vocab, [_right(), _left()])

    assert merge_bilateral(once, vocab=vocab).evidence == once.evidence


def test_concepts_are_merged_independently(vocab: Vocabulary) -> None:
    evidence = [
        _right(),
        _left(),
        entry("r9", "ALPHA", A.PRESENT_DEFINITE, side=Side.RIGHT),
        entry("l9", "ALPHA", A.PRESENT_PROBABLE, side=Side.LEFT, region="region_left"),
        entry("x9", "BETA", A.PRESENT_DEFINITE, side=Side.RIGHT),
    ]
    merged = _merged(_merge(vocab, evidence))

    assert [(m.concept, m.assertion, m.derived_from) for m in merged] == [
        ("GAMMA", A.PRESENT_DEFINITE, ["r1", "l1"]),
        ("ALPHA", A.PRESENT_PROBABLE, ["r9", "l9"]),
    ]


def test_other_entries_are_never_merged(vocab: Vocabulary) -> None:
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

    assert _merge(vocab, [right, left]).evidence == [right, left]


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
    vocab: Vocabulary, right_zone: Zone, left_zone: Zone, expected: Zone
) -> None:
    (merged,) = _merged(_merge(vocab, [_right(zone=right_zone), _left(zone=left_zone)]))

    assert merged.zone is expected


@pytest.mark.parametrize(
    ("right_sev", "left_sev", "expected"),
    [("n/a", "n/a", "n/a"), ("mild", "mild", "mild"), ("mild", "moderate", "n/a")],
)
def test_merged_severity_kept_if_equal_else_na(
    vocab: Vocabulary, right_sev: str, left_sev: str, expected: str
) -> None:
    (merged,) = _merged(_merge(vocab, [_right(severity=right_sev), _left(severity=left_sev)]))

    assert merged.severity == expected


def test_merged_region_is_the_right_side_sources_region(vocab: Vocabulary) -> None:
    """S3: never used for attribution, which goes through derived_from (§7.2, D10)."""
    for evidence in ([_right(), _left()], [_left(), _right()]):
        (merged,) = _merged(_merge(vocab, evidence))
        assert merged.region == "region_right"


def test_merged_source_node_and_input_shared_or_joined(vocab: Vocabulary) -> None:
    (joined,) = _merged(_merge(vocab, [_right(input="crop:right"), _left(input="crop:left")]))
    (shared,) = _merged(
        _merge(vocab, [_right(source_node="assess_lungs"), _left(source_node="assess_lungs")])
    )

    assert (joined.source_node, joined.input) == (
        "assess_right+assess_left",
        "crop:right+crop:left",
    )
    assert (shared.source_node, shared.input) == ("assess_lungs", "full")


def test_merged_support_is_both_sources_support(vocab: Vocabulary) -> None:
    s1 = Support(source=SupportSource.VLM_FULL, agrees=True)
    s2 = Support(source=SupportSource.CLASSIFIER, agrees=False)
    (merged,) = _merged(_merge(vocab, [_right(support=[s1]), _left(support=[s2])]))

    assert merged.support == [s1, s2]


def test_merge_leaves_input_unchanged(vocab: Vocabulary) -> None:
    state = make_state(evidence=[_right(), _left()])
    before = snapshot(state)

    merge_bilateral(state, vocab=vocab)

    assert snapshot(state) == before


# ---------------------------------------------------------------------------
# D5 study_normal
# ---------------------------------------------------------------------------


def _with(state: State, statuses: dict[str, RegionStatus], assertions: list[Assertion]) -> State:
    """`state` with some region statuses overridden and extra ALPHA entries in region_right."""
    new = state.model_copy(deep=True)
    new.regions = {
        r: rs.model_copy(update={"status": statuses.get(r, rs.status)})
        for r, rs in new.regions.items()
    }
    extra = [entry(f"x{i}", "ALPHA", a) for i, a in enumerate(assertions)]
    new.evidence = [*new.evidence, *extra]
    return new


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("statuses", "assertions", "expected"),
    [
        ({}, [], StudyNormal.TRUE),
        ({}, [A.ABSENT], StudyNormal.TRUE),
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
    vocab: Vocabulary,
    statuses: dict[str, RegionStatus],
    assertions: list[Assertion],
    expected: StudyNormal,
) -> None:
    state = _with(read_all(vocab), statuses, assertions)

    assert derive_study_normal(state, vocab=vocab) is expected


@pytest.mark.integrity
def test_present_other_entry_makes_study_not_normal(vocab: Vocabulary) -> None:
    state = read_all(vocab)
    state.evidence = [
        *state.evidence,
        entry("o1", OTHER_CONCEPT_ID, A.PRESENT_PROBABLE, other_text="small", side=Side.NA),
    ]

    assert derive_study_normal(state, vocab=vocab) is StudyNormal.FALSE


@pytest.mark.integrity
def test_empty_state_is_undetermined(vocab: Vocabulary) -> None:
    """Review blocker: no regions at all is not a normal study."""
    assert derive_study_normal(make_state(regions={}), vocab=vocab) is StudyNormal.UNDETERMINED


@pytest.mark.integrity
def test_state_missing_a_vocabulary_region_is_undetermined(vocab: Vocabulary) -> None:
    state = read_all(vocab)
    state.regions = {r: rs for r, rs in state.regions.items() if r != "region_none"}
    state.evidence = [e for e in state.evidence if e.region != "region_none"]

    assert derive_study_normal(state, vocab=vocab) is StudyNormal.UNDETERMINED


def test_vocab_is_a_required_keyword(vocab: Vocabulary) -> None:
    with pytest.raises(TypeError):
        derive_study_normal(read_all(vocab))  # type: ignore[call-arg]


# ---------------------------------------------------------------------------
# unanswered pertinent-negative questions (0005 amendment)
# ---------------------------------------------------------------------------


def test_no_unanswered_when_every_question_answered(vocab: Vocabulary) -> None:
    assert unanswered_pertinent_negatives(read_all(vocab), vocab) == {}


def test_unanswered_questions_listed_per_region(vocab: Vocabulary) -> None:
    state = read_all(vocab, skip=frozenset({("region_right", "GAMMA"), ("region_none", "EPSILON")}))

    assert unanswered_pertinent_negatives(state, vocab) == {
        "region_right": ["GAMMA"],
        "region_none": ["EPSILON"],
    }


def test_findings_entry_answers_the_question(vocab: Vocabulary) -> None:
    state = read_all(vocab, skip=frozenset({("region_right", "GAMMA")}))
    state = record(
        vocab,
        state,
        ["region_right"],
        [answer("region_right", "GAMMA", A.PRESENT_PROBABLE, Side.RIGHT)],
        call_id="c2",
    ).state

    assert unanswered_pertinent_negatives(state, vocab) == {}


def test_question_not_queried_in_an_assessed_region_is_unanswered(vocab: Vocabulary) -> None:
    """The vocabulary's yes/no set is the reference, not what the state says was queried."""
    state = read_all(vocab)
    right = state.regions["region_right"]
    state.regions = {
        **state.regions,
        "region_right": right.model_copy(update={"queried_concepts": ["BETA", "GAMMA", "OTHER"]}),
    }

    assert unanswered_pertinent_negatives(state, vocab) == {"region_right": ["ALPHA"]}


def test_unread_and_not_assessed_regions_are_not_listed(vocab: Vocabulary) -> None:
    state = mark_not_assessed(
        make_state(), ["region_right"], qsets(vocab, "region_right"), FailureCode.PARSE_FAIL
    )

    assert unanswered_pertinent_negatives(state, vocab) == {}


def test_non_pertinent_concepts_are_never_listed(vocab: Vocabulary) -> None:
    unanswered = unanswered_pertinent_negatives(
        read_all(vocab, skip=frozenset({("region_right", "ALPHA")})), vocab
    )

    assert unanswered == {"region_right": ["ALPHA"]}  # BETA (asked, not pertinent) absent


@pytest.mark.integrity
def test_unanswered_negative_question_gives_undetermined(vocab: Vocabulary) -> None:
    """An empty reply must not make the study normal (hollow-coverage threat, spec §16)."""
    state = read_all(vocab, skip=frozenset({("region_mixed", "GAMMA")}))

    assert derive_study_normal(state, vocab=vocab) is StudyNormal.UNDETERMINED


@pytest.mark.integrity
def test_known_finding_beats_unanswered_question(vocab: Vocabulary) -> None:
    state = read_all(vocab, skip=frozenset({("region_mixed", "GAMMA")}))
    state = record(
        vocab,
        state,
        ["region_none"],
        [answer("region_none", "EPSILON", A.PRESENT_DEFINITE, Side.NA)],
        call_id="c2",
    ).state

    assert derive_study_normal(state, vocab=vocab) is StudyNormal.FALSE
