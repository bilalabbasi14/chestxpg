"""VERIFY_EVIDENCE runner, variants V1-V3 (spec §5.3, §5.4; R4, R7; decision 0010 answers
2 and 5)."""

import pytest

from chestxpg.backends.scripted import UNPARSABLE, ScriptedTextLLM
from chestxpg.backends.types import TextLLMRole
from chestxpg.enums import Assertion, RegionStatus, Side
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph, NodeType, VerifyEvidenceNode
from chestxpg.state import (
    Conflict,
    ConflictStatus,
    EvidenceEntry,
    State,
    Support,
    SupportSource,
)
from chestxpg.vocab import Vocabulary
from tests.unit.executor.runners.conftest import Ran, entry, run_node, state_with

A = Assertion
ASSESSED = {r: RegionStatus.ASSESSED for r in ["lung_right", "lung_left", "pleura", "heart"]}
VARIANTS = ["V1_independent_support", "V2_keep_full_read", "V3_trust_crop"]


def _verify(
    vocab: Vocabulary, graph: Graph, state: State, variant: str = VARIANTS[0], flags=None
) -> tuple[Ran, ScriptedTextLLM]:
    node = VerifyEvidenceNode(id="verify", type=NodeType.VERIFY_EVIDENCE, variant=variant)
    llm = ScriptedTextLLM({TextLLMRole.VERIFIER: [{"flags": flags or []}]})
    return run_node(vocab, graph, node, state, make_backends(text_llm=llm)), llm


def crop(assertion: Assertion, agrees: bool, side: Side = Side.RIGHT) -> Support:
    return Support(source=SupportSource.VLM_CROP, agrees=agrees, assertion=assertion, side=side)


def classifier(agrees: bool | None, assertion: Assertion | None = None) -> Support:
    return Support(source=SupportSource.CLASSIFIER, agrees=agrees, assertion=assertion)


def _by_id(state: State) -> dict[str, EvidenceEntry]:
    return {e.entry_id: e for e in state.evidence}


def _pair(*, present_support: list[Support] | None = None) -> State:
    """A findings present_* and a yes/no absent for one concept, linked as a conflict."""
    present = entry(
        "p", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT, support=present_support
    )
    absent = entry("a", "AIR_LEAK", A.ABSENT, "lung_right", Side.RIGHT)
    state = state_with(ASSESSED, [present, absent])
    state.conflicts = [
        Conflict(entry_ids=["p", "a"], type="finding_vs_yes_no", status=ConflictStatus.OPEN)
    ]
    return state


# ---------------------------------------------------------------------------
# assertion conflicts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("variant", ["V1_independent_support", "V3_trust_crop"])
def test_unsupported_finding_vs_yes_no_becomes_indeterminate(
    vocab: Vocabulary, graph: Graph, variant: str
) -> None:
    ran, _ = _verify(vocab, graph, _pair(), variant)

    assert {e.assertion for e in ran.state.evidence} == {A.INDETERMINATE}
    assert ran.state.conflicts[0].status is ConflictStatus.DOWNGRADED


def test_v2_keeps_the_full_image_reads(vocab: Vocabulary, graph: Graph) -> None:
    ran, _ = _verify(vocab, graph, _pair(), "V2_keep_full_read")

    assert [e.assertion for e in ran.state.evidence] == [A.PRESENT_DEFINITE, A.ABSENT]
    assert ran.state.conflicts[0].status is ConflictStatus.RESOLVED


def test_v1_resolves_toward_the_independently_supported_side(
    vocab: Vocabulary, graph: Graph
) -> None:
    state = _pair(present_support=[crop(A.PRESENT_DEFINITE, agrees=True)])
    ran, _ = _verify(vocab, graph, state)

    assert {e.assertion for e in ran.state.evidence} == {A.PRESENT_DEFINITE}
    assert ran.state.conflicts[0].status is ConflictStatus.RESOLVED


def test_single_entry_with_a_disagreeing_crop_read(vocab: Vocabulary, graph: Graph) -> None:
    present = entry(
        "p",
        "AIR_LEAK",
        A.PRESENT_DEFINITE,
        "lung_right",
        Side.RIGHT,
        support=[crop(A.ABSENT, agrees=False)],
    )
    results = {
        v: _verify(vocab, graph, state_with(ASSESSED, [present]), v)[0].state.evidence[0].assertion
        for v in VARIANTS
    }

    assert results == {
        "V1_independent_support": A.INDETERMINATE,  # unresolved disagreement (§5.3)
        "V2_keep_full_read": A.PRESENT_DEFINITE,  # one disagreeing source is not enough
        "V3_trust_crop": A.INDETERMINATE,  # toward the crop, but never creates absent
    }


def test_v2_two_disagreeing_sources_make_it_indeterminate(vocab: Vocabulary, graph: Graph) -> None:
    present = entry(
        "p",
        "AIR_LEAK",
        A.PRESENT_DEFINITE,
        "lung_right",
        Side.RIGHT,
        support=[crop(A.ABSENT, agrees=False), classifier(False)],
    )
    ran, _ = _verify(vocab, graph, state_with(ASSESSED, [present]), "V2_keep_full_read")

    assert ran.state.evidence[0].assertion is A.INDETERMINATE


def test_v3_trusts_a_crop_read_that_says_present(vocab: Vocabulary, graph: Graph) -> None:
    indeterminate = entry(
        "p",
        "AIR_LEAK",
        A.INDETERMINATE,
        "lung_right",
        Side.RIGHT,
        support=[crop(A.PRESENT_DEFINITE, agrees=False)],
    )
    ran, _ = _verify(vocab, graph, state_with(ASSESSED, [indeterminate]), "V3_trust_crop")

    assert ran.state.evidence[0].assertion is A.PRESENT_DEFINITE


@pytest.mark.parametrize("variant", VARIANTS)
def test_probe_split_becomes_indeterminate(vocab: Vocabulary, graph: Graph, variant: str) -> None:
    fluid = entry("f", "PLEURAL_FLUID", A.PRESENT_DEFINITE, "pleura", Side.LEFT)
    state = state_with(ASSESSED, [fluid])
    state.conflicts = [Conflict(entry_ids=["f"], type="probe_split", status=ConflictStatus.OPEN)]
    ran, _ = _verify(vocab, graph, state, variant)

    assert ran.state.evidence[0].assertion is A.INDETERMINATE


# ---------------------------------------------------------------------------
# side conflicts (R7) and classifier disagreement (V1 rule 3)
# ---------------------------------------------------------------------------


@pytest.mark.integrity
@pytest.mark.parametrize("variant", VARIANTS)
def test_unresolved_side_conflict_sets_side_na_and_flags(
    vocab: Vocabulary, graph: Graph, variant: str
) -> None:
    """R7: side is never guessed."""
    fluid = entry(
        "f",
        "PLEURAL_FLUID",
        A.PRESENT_DEFINITE,
        "pleura",
        Side.RIGHT,
        support=[crop(A.PRESENT_DEFINITE, agrees=True, side=Side.LEFT)],
    )
    ran, _ = _verify(vocab, graph, state_with(ASSESSED, [fluid]), variant)

    (updated,) = ran.state.evidence
    assert updated.side is Side.NA
    assert updated.assertion is A.PRESENT_DEFINITE
    side_conflicts = [c for c in ran.state.conflicts if c.type == "side_conflict"]
    assert [c.entry_ids for c in side_conflicts] == [["f"]]


def test_classifier_disagreement_without_conflict_is_a_flag_only(
    vocab: Vocabulary, graph: Graph
) -> None:
    present = entry(
        "p", "PLEURAL_FLUID", A.PRESENT_DEFINITE, "pleura", Side.LEFT, support=[classifier(False)]
    )
    ran, _ = _verify(vocab, graph, state_with(ASSESSED, [present]))

    assert ran.state.evidence == [present]
    (flag,) = ran.state.conflicts
    assert (flag.type, flag.status) == ("classifier_disagreement", ConflictStatus.OPEN)


@pytest.mark.parametrize("variant", VARIANTS)
def test_neutral_classifier_support_is_no_disagreement(
    vocab: Vocabulary, graph: Graph, variant: str
) -> None:
    """V7-12: neutral support is neither flagged nor resolved against, in any variant."""
    uncertain = entry(
        "u",
        "PLEURAL_FLUID",
        A.INDETERMINATE,
        "pleura",
        Side.LEFT,
        support=[classifier(None, A.ABSENT), classifier(None, A.PRESENT_DEFINITE)],
    )
    ran, _ = _verify(vocab, graph, state_with(ASSESSED, [uncertain]), variant)

    assert ran.state.evidence == [uncertain]
    assert [c.type for c in ran.state.conflicts] == []


def test_neutral_classifier_support_never_backs_a_resolution(
    vocab: Vocabulary, graph: Graph
) -> None:
    """V1 rule 1 needs independent agreement: a neutral classifier reading is not backing,
    so the group is downgraded rather than resolved (R4: never toward absent)."""
    uncertain = entry(
        "u",
        "AIR_LEAK",
        A.INDETERMINATE,
        "lung_right",
        Side.RIGHT,
        support=[classifier(None, A.ABSENT)],
    )
    absent = entry("a", "AIR_LEAK", A.ABSENT, "lung_right", Side.RIGHT)
    state = state_with(ASSESSED, [uncertain, absent])
    state.conflicts = [
        Conflict(entry_ids=["u", "a"], type="finding_vs_yes_no", status=ConflictStatus.OPEN)
    ]
    ran, _ = _verify(vocab, graph, state)

    (group,) = [c for c in ran.state.conflicts if c.type == "finding_vs_yes_no"]
    assert group.status is ConflictStatus.DOWNGRADED
    assert {e.entry_id: e.assertion for e in ran.state.evidence} == {
        "u": A.INDETERMINATE,
        "a": A.INDETERMINATE,
    }


def test_classifier_and_zoom_agreeing_against_the_region_read(
    vocab: Vocabulary, graph: Graph
) -> None:
    """V1 rule 3: unless a zoom read agrees with the classifier."""
    absent = entry(
        "a",
        "PLEURAL_FLUID",
        A.ABSENT,
        "pleura",
        Side.LEFT,
        support=[
            classifier(False, A.PRESENT_DEFINITE),
            crop(A.PRESENT_PROBABLE, agrees=False, side=Side.LEFT),
        ],
    )
    ran, _ = _verify(vocab, graph, state_with(ASSESSED, [absent]))

    assert ran.state.evidence[0].assertion is A.PRESENT_PROBABLE


# ---------------------------------------------------------------------------
# quality flags (answer 5) and advisory LLM flags (answer 2)
# ---------------------------------------------------------------------------


@pytest.mark.integrity
@pytest.mark.parametrize("variant", VARIANTS)
def test_quality_flag_hedges_findings_but_keeps_absent(
    vocab: Vocabulary, graph: Graph, variant: str
) -> None:
    present = entry("p", "PLEURAL_FLUID", A.PRESENT_DEFINITE, "pleura", Side.LEFT)
    absent = entry("a", "AIR_LEAK", A.ABSENT, "pleura", Side.NA)
    other_region = entry("o", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    state = state_with(ASSESSED, [present, absent, other_region])
    state.quality.flags = ["pleura"]
    ran, _ = _verify(vocab, graph, state, variant)

    by_id = _by_id(ran.state)
    assert by_id["p"].assertion is A.INDETERMINATE  # §5.3
    assert by_id["a"].assertion is A.ABSENT  # stays absent; just not writable
    assert by_id["o"].assertion is A.PRESENT_DEFINITE


def test_llm_flags_are_advisory(vocab: Vocabulary, graph: Graph) -> None:
    present = entry("p", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    ran, llm = _verify(
        vocab,
        graph,
        state_with(ASSESSED, [present]),
        flags=[{"entry_ids": ["p"], "reason": "implausible"}],
    )

    assert ran.state.evidence == [present]  # never changes an entry on its own
    (flag,) = ran.state.conflicts
    assert (flag.type, flag.entry_ids, flag.status) == ("llm_flag", ["p"], ConflictStatus.OPEN)
    (request,) = llm.calls(TextLLMRole.VERIFIER)
    assert request.template_id == "verifier:V1"
    assert request.evidence == [present]


def test_the_review_request_carries_its_generated_schema(vocab: Vocabulary, graph: Graph) -> None:
    """Decision 0017 item 9: the reply's schema is generated next to its parser."""
    from jsonschema import Draft202012Validator

    from chestxpg.executor.runners._verify import VERIFIER_SCHEMA

    present = entry("p", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    _, llm = _verify(vocab, graph, state_with(ASSESSED, [present]))

    (request,) = llm.calls(TextLLMRole.VERIFIER)
    assert request.output_schema == VERIFIER_SCHEMA
    Draft202012Validator(VERIFIER_SCHEMA).validate({"flags": []})
    # flat, as every injected schema (decision 0017 amendment 2026-11-12)
    assert "$defs" not in str(VERIFIER_SCHEMA) and "$ref" not in str(VERIFIER_SCHEMA)
    Draft202012Validator(VERIFIER_SCHEMA).validate(
        {"flags": [{"entry_ids": ["p"], "reason": "two sides"}]}
    )


def test_unparsable_llm_review_changes_nothing(vocab: Vocabulary, graph: Graph) -> None:
    node = VerifyEvidenceNode(id="verify", type=NodeType.VERIFY_EVIDENCE, variant=VARIANTS[0])
    llm = ScriptedTextLLM({TextLLMRole.VERIFIER: [UNPARSABLE]})
    present = entry("p", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    ran = run_node(vocab, graph, node, state_with(ASSESSED, [present]), make_backends(text_llm=llm))

    assert ran.state.evidence == [present] and ran.state.conflicts == []
    assert len(ran.ctx.calls) == 1


# ---------------------------------------------------------------------------
# R4: the verifier never adds entries and never creates absent
# ---------------------------------------------------------------------------


def _battery() -> list[State]:
    states = [_pair(), _pair(present_support=[crop(A.PRESENT_DEFINITE, True)])]
    present = entry(
        "p",
        "AIR_LEAK",
        A.PRESENT_DEFINITE,
        "lung_right",
        Side.RIGHT,
        support=[crop(A.ABSENT, False), classifier(False, A.ABSENT)],
    )
    states.append(state_with(ASSESSED, [present]))
    flagged = state_with(
        ASSESSED,
        [
            entry(
                "i",
                "BIG_HEART",
                A.INDETERMINATE,
                "heart",
                Side.NA,
                support=[classifier(False, A.ABSENT)],
            )
        ],
    )
    flagged.quality.flags = ["heart"]
    states.append(flagged)
    return states


@pytest.mark.integrity
@pytest.mark.parametrize("variant", VARIANTS)
def test_r4_verifier_never_adds_entries_or_creates_absent(
    vocab: Vocabulary, graph: Graph, variant: str
) -> None:
    for state in _battery():
        before = _by_id(state)
        ran, _ = _verify(
            vocab, graph, state, variant, flags=[{"entry_ids": list(before), "reason": "x"}]
        )
        after = _by_id(ran.state)
        assert list(after) == list(before)
        for entry_id, new in after.items():
            if new.assertion is A.ABSENT:
                assert before[entry_id].assertion is A.ABSENT


# ---------------------------------------------------------------------------
# certainty mismatch between unsided and sided entries (decision 0010)
# ---------------------------------------------------------------------------


def _mismatch(*, sided_support: list[Support] | None = None) -> State:
    """Right lung read: indeterminate, sided. Full-image pleura read: definite, unsided."""
    sided = entry("s", "AIR_LEAK", A.INDETERMINATE, "lung_right", Side.RIGHT, support=sided_support)
    unsided = entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA)
    return state_with(ASSESSED, [sided, unsided])


def _mismatches(state: State) -> list[Conflict]:
    return [c for c in state.conflicts if c.type == "certainty_mismatch"]


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("variant", "support", "expected", "status"),
    [
        # V1: no independent support -> indeterminate
        ("V1_independent_support", None, A.INDETERMINATE, ConflictStatus.DOWNGRADED),
        # V1: an independent read backs the sided (indeterminate) entry
        (
            "V1_independent_support",
            [crop(A.INDETERMINATE, agrees=True)],
            A.INDETERMINATE,
            ConflictStatus.RESOLVED,
        ),
        # V2: keep the full-image reads (fewer than two independent disagreements)
        ("V2_keep_full_read", None, None, ConflictStatus.RESOLVED),
        # V3: toward the crop read
        (
            "V3_trust_crop",
            [crop(A.PRESENT_DEFINITE, agrees=False)],
            A.PRESENT_DEFINITE,
            ConflictStatus.RESOLVED,
        ),
        # V3 without a crop read -> V1
        ("V3_trust_crop", None, A.INDETERMINATE, ConflictStatus.DOWNGRADED),
    ],
)
def test_certainty_mismatch_is_resolved_by_the_variant(
    vocab: Vocabulary,
    graph: Graph,
    variant: str,
    support: list[Support] | None,
    expected: Assertion | None,
    status: ConflictStatus,
) -> None:
    state = _mismatch(sided_support=support)
    ran, _ = _verify(vocab, graph, state, variant)

    (conflict,) = _mismatches(ran.state)
    assert conflict.entry_ids == ["s", "u"]
    assert conflict.status is status
    by_id = _by_id(ran.state)
    if expected is None:  # kept as read
        assert (by_id["s"].assertion, by_id["u"].assertion) == (A.INDETERMINATE, A.PRESENT_DEFINITE)
    else:
        assert {by_id["s"].assertion, by_id["u"].assertion} == {expected}
    assert all(e.assertion is not A.ABSENT for e in ran.state.evidence)  # R4


def test_no_mismatch_when_the_unsided_entry_is_not_more_certain(
    vocab: Vocabulary, graph: Graph
) -> None:
    sided = entry("s", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    unsided = entry("u", "AIR_LEAK", A.INDETERMINATE, "pleura", Side.NA)
    ran, _ = _verify(vocab, graph, state_with(ASSESSED, [sided, unsided]))

    assert _mismatches(ran.state) == []
    assert ran.state.evidence == [sided, unsided]


def test_no_mismatch_when_both_sides_are_present(vocab: Vocabulary, graph: Graph) -> None:
    """With a right and a left entry the writer never joins, so there is nothing to align."""
    right = entry("r", "AIR_LEAK", A.INDETERMINATE, "lung_right", Side.RIGHT)
    left = entry("l", "AIR_LEAK", A.INDETERMINATE, "lung_left", Side.LEFT)
    unsided = entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA)
    ran, _ = _verify(vocab, graph, state_with(ASSESSED, [right, left, unsided]))

    assert _mismatches(ran.state) == []


@pytest.mark.integrity
def test_after_the_verifier_the_joined_sentence_is_written(vocab: Vocabulary, graph: Graph) -> None:
    from chestxpg.executor.runners import plan_report

    ran, _ = _verify(vocab, graph, _mismatch())

    assert [(s.text, s.entry_ids) for s in plan_report(ran.state, vocab)] == [
        ("Possible right air leak.", ["s", "u"])
    ]


# ---------------------------------------------------------------------------
# VERIFY_EVIDENCE makes no model call (researcher decision 2026-11-23, spec v0.8 §20 #47)
# ---------------------------------------------------------------------------

NO_REVIEW = "the verifier still has its advisory LLM review"


@pytest.mark.xfail(strict=True, reason=NO_REVIEW)
@pytest.mark.parametrize("variant", VARIANTS)
def test_the_verifier_makes_no_model_call(vocab: Vocabulary, graph: Graph, variant: str) -> None:
    present = entry("p", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    ran, llm = _verify(
        vocab,
        graph,
        state_with(ASSESSED, [present]),
        variant=variant,
        flags=[{"entry_ids": ["p"], "reason": "a review would have flagged it"}],
    )

    assert ran.ctx.calls == [] and llm.calls(TextLLMRole.VERIFIER) == []
    assert ran.state.evidence == [present]
    assert all(c.type != "llm_flag" for c in ran.state.conflicts)


@pytest.mark.xfail(strict=True, reason=NO_REVIEW)
def test_the_review_s_reply_schema_is_gone() -> None:
    import chestxpg.executor.runners._verify as verify

    assert not hasattr(verify, "VERIFIER_SCHEMA")
