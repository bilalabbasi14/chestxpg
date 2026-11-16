"""RECORD, ZOOM, PROBE and SECOND_READ runners (spec §3.2, §4.5 R6, §5.1, §5.3; decision
0010 answers 1 and 6)."""

import pytest

from chestxpg.backends.scripted import UNPARSABLE, ScriptedClassifier, ScriptedVLM
from chestxpg.enums import Assertion, Outcome, RegionStatus, Side
from chestxpg.executor.runners import ClassifierLabel, RunnerConfig
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph, NodeType, ProbeNode, RecordNode, SecondReadNode
from chestxpg.state import PathStep, SupportSource
from chestxpg.vocab import Vocabulary
from tests.unit.executor.runners.conftest import entry, node_of, run_node, state_with

A = Assertion
ASSESSED = {r: RegionStatus.ASSESSED for r in ["lung_right", "lung_left", "pleura", "heart"]}


def _zoom(vocab: Vocabulary, graph: Graph, state, script: list, **node_fields):
    node = node_of(graph, "zoom_lung_right")
    if node_fields:
        node = node.model_copy(update=node_fields)
    vlm = ScriptedVLM({f"zoom:{node.concept}": script})  # type: ignore[union-attr]
    ran = run_node(vocab, graph, node, state, make_backends(vlm=vlm))
    return ran, vlm


def _after_lung_read(*entries):
    """A state whose path has just run assess_lung_right (the zoom's region read)."""
    state = state_with(ASSESSED, list(entries))
    state.path = [PathStep(step=0, node_id="assess_lung_right", outcome=Outcome.OK)]
    return state


# ---------------------------------------------------------------------------
# RECORD
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_record_merges_right_and_left_lung_entries(vocab: Vocabulary, graph: Graph) -> None:
    state = state_with(
        ASSESSED,
        [
            entry("r", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
            entry("l", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_left", Side.LEFT),
        ],
    )
    ran = run_node(vocab, graph, RecordNode(id="record", type=NodeType.RECORD), state)

    merged = [e for e in ran.state.evidence if e.derived_from]
    assert [(e.concept, e.side, e.derived_from) for e in merged] == [
        ("LUNG_SPOT", Side.BILATERAL, ["r", "l"])
    ]
    assert ran.ctx.calls == []


# ---------------------------------------------------------------------------
# ZOOM
# ---------------------------------------------------------------------------


def test_zoom_attaches_support_to_the_matching_entry(vocab: Vocabulary, graph: Graph) -> None:
    indeterminate = entry("e1", "AIR_LEAK", A.INDETERMINATE, "lung_right", Side.RIGHT)
    ran, vlm = _zoom(
        vocab, graph, _after_lung_read(indeterminate), [{"assertion": "present_definite"}]
    )

    (updated,) = ran.state.evidence  # never a duplicate entry
    (support,) = updated.support
    assert updated.assertion is A.INDETERMINATE  # only the verifier changes assertions
    assert (support.source, support.agrees, support.assertion, support.side) == (
        SupportSource.VLM_CROP,
        False,
        A.PRESENT_DEFINITE,
        Side.RIGHT,
    )
    assert support.call_id == ran.ctx.calls[0].call_id
    (request,) = vlm.requests
    assert request.template_id == "zoom:AIR_LEAK"
    assert request.crop == "crop:right"
    assert request.finding_concepts == ["AIR_LEAK"]
    assert request.yes_no_concepts == []  # the prior answer is never shown (§5.1)


def test_zoom_agreeing_with_the_entry(vocab: Vocabulary, graph: Graph) -> None:
    present = entry("e1", "AIR_LEAK", A.PRESENT_PROBABLE, "lung_right", Side.RIGHT)
    ran, _ = _zoom(vocab, graph, _after_lung_read(present), [{"assertion": "present_definite"}])

    assert ran.state.evidence[0].support[0].agrees is True


def test_zoom_without_a_matching_entry_adds_a_finding(vocab: Vocabulary, graph: Graph) -> None:
    """0010 answer 1: a read is not the verifier; region = the last ASSESS asking it."""
    ran, _ = _zoom(vocab, graph, _after_lung_read(), [{"assertion": "indeterminate"}])

    (new,) = ran.state.evidence
    assert (new.concept, new.assertion, new.region, new.side) == (
        "AIR_LEAK",
        A.INDETERMINATE,
        "lung_right",
        Side.RIGHT,
    )
    assert (new.source_node, new.input, new.call_id) == (
        "zoom_lung_right",
        "crop:right",
        ran.ctx.calls[0].call_id,
    )
    assert new.support[0].source is SupportSource.VLM_CROP


@pytest.mark.integrity
def test_zoom_never_creates_an_absent_entry(vocab: Vocabulary, graph: Graph) -> None:
    ran, _ = _zoom(vocab, graph, _after_lung_read(), [{"assertion": "absent"}])

    assert ran.state.evidence == []


def test_zoom_entry_on_the_other_side_is_not_matched(vocab: Vocabulary, graph: Graph) -> None:
    left = entry("e1", "AIR_LEAK", A.INDETERMINATE, "lung_left", Side.LEFT)
    ran, _ = _zoom(vocab, graph, _after_lung_read(left), [{"assertion": "absent"}])

    assert ran.state.evidence == [left]


def test_unparsable_zoom_changes_nothing(vocab: Vocabulary, graph: Graph) -> None:
    present = entry("e1", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    ran, _ = _zoom(vocab, graph, _after_lung_read(present), [UNPARSABLE])

    assert ran.outcome is Outcome.PARSE_FAIL
    assert ran.state.evidence == [present]


# ---------------------------------------------------------------------------
# PROBE (answer 6: k=5 needs >= 4 agreeing, k=3 needs 3/3)
# ---------------------------------------------------------------------------


def _probe(vocab: Vocabulary, graph: Graph, state, answers: list[str], k: int):
    node = node_of(graph, "probe_pleura")
    assert isinstance(node, ProbeNode)
    node = node.model_copy(update={"k": k})
    vlm = ScriptedVLM({"probe:PLEURAL_FLUID": [{"assertion": a} for a in answers]})
    state.path = [PathStep(step=0, node_id="assess_pleura", outcome=Outcome.OK)]
    ran = run_node(vocab, graph, node, state, make_backends(vlm=vlm))
    return ran, vlm


FLUID = entry("f1", "PLEURAL_FLUID", A.INDETERMINATE, "pleura", Side.LEFT)


@pytest.mark.parametrize(
    ("answers", "split"),
    [
        (["present_definite"] * 3, False),
        (["present_definite", "present_probable", "present_definite"], False),  # same polarity
        (["present_definite", "present_definite", "absent"], True),
        (["present_definite"] * 4 + ["absent"], False),  # k=5: 4/5 agree
        (["present_definite"] * 3 + ["absent"] * 2, True),  # k=5: 3/5 is a split
    ],
)
def test_probe_agreement_threshold(
    vocab: Vocabulary, graph: Graph, answers: list[str], split: bool
) -> None:
    ran, vlm = _probe(vocab, graph, state_with(ASSESSED, [FLUID]), answers, k=len(answers))

    assert len(vlm.requests) == len(answers)  # k calls
    assert {r.decoding.temperature for r in vlm.requests} == {0.7}  # §9.2: > 0
    assert [c.type for c in ran.state.conflicts] == (["probe_split"] if split else [])
    (updated,) = ran.state.evidence
    assert updated.support[-1].source is SupportSource.PROBE


def test_probe_split_conflict_names_the_entries(vocab: Vocabulary, graph: Graph) -> None:
    ran, _ = _probe(
        vocab, graph, state_with(ASSESSED, [FLUID]), ["present_definite", "absent", "absent"], 3
    )

    assert ran.state.conflicts[0].entry_ids == ["f1"]


def test_agreed_probe_without_an_entry_adds_a_finding(vocab: Vocabulary, graph: Graph) -> None:
    ran, _ = _probe(vocab, graph, state_with(ASSESSED), ["present_probable"] * 3, 3)

    (new,) = ran.state.evidence
    assert (new.concept, new.region, new.source_node) == ("PLEURAL_FLUID", "pleura", "probe_pleura")


# ---------------------------------------------------------------------------
# SECOND_READ (classifier + fixture label table, §20 #39 open)
# ---------------------------------------------------------------------------

TABLE = {"effusion": ClassifierLabel(concept="PLEURAL_FLUID", threshold=0.5)}


def _second_read(vocab: Vocabulary, graph: Graph, state, probability: float):
    node = SecondReadNode(id="second_read", type=NodeType.SECOND_READ)
    classifier = ScriptedClassifier({"effusion": probability, "unmapped": 0.9})
    config = RunnerConfig(classifier_table=TABLE)
    return run_node(vocab, graph, node, state, make_backends(classifier=classifier), config=config)


@pytest.mark.parametrize(
    ("assertion", "probability", "agrees"),
    [
        (A.PRESENT_DEFINITE, 0.9, True),
        (A.PRESENT_DEFINITE, 0.1, False),
        (A.ABSENT, 0.9, False),
        (A.ABSENT, 0.1, True),
    ],
)
def test_classifier_reading_becomes_support(
    vocab: Vocabulary, graph: Graph, assertion: Assertion, probability: float, agrees: bool
) -> None:
    fluid = entry("f1", "PLEURAL_FLUID", assertion, "pleura", Side.LEFT)
    ran = _second_read(vocab, graph, state_with(ASSESSED, [fluid]), probability)

    (updated,) = ran.state.evidence
    assert updated.assertion is assertion  # flag only: never changes the entry
    (support,) = updated.support
    assert (support.source, support.agrees) == (SupportSource.CLASSIFIER, agrees)
    assert ran.state.conflicts == []
    assert len(ran.ctx.calls) == 1


@pytest.mark.parametrize(
    ("probability", "said"), [(0.9, A.PRESENT_DEFINITE), (0.1, A.ABSENT)], ids=["above", "below"]
)
def test_classifier_support_on_an_indeterminate_entry_is_neutral(
    vocab: Vocabulary, graph: Graph, probability: float, said: Assertion
) -> None:
    """V7-12: recorded, with what the classifier said, but neither agreement nor
    disagreement (ZOOM's three polarities: a "no" does not support an uncertain read)."""
    fluid = entry("f1", "PLEURAL_FLUID", A.INDETERMINATE, "pleura", Side.LEFT)
    ran = _second_read(vocab, graph, state_with(ASSESSED, [fluid]), probability)

    (updated,) = ran.state.evidence
    assert updated.assertion is A.INDETERMINATE
    (support,) = updated.support
    assert (support.source, support.agrees, support.assertion) == (
        SupportSource.CLASSIFIER,
        None,
        said,
    )
    assert ran.state.conflicts == []


def test_classifier_never_adds_entries(vocab: Vocabulary, graph: Graph) -> None:
    ran = _second_read(vocab, graph, state_with(ASSESSED), 0.99)

    assert ran.state.evidence == []


# ---------------------------------------------------------------------------
# SECOND_READ target concepts (decision 0019)
# ---------------------------------------------------------------------------

TARGETS = "SECOND_READ has no target concepts yet"
TWO_ROWS = {
    "effusion": ClassifierLabel(concept="PLEURAL_FLUID", threshold=0.5),
    "spot": ClassifierLabel(concept="LUNG_SPOT", threshold=0.5),
}


def _targeted_read(vocab: Vocabulary, graph: Graph, state, concepts: list[str]):
    node = SecondReadNode.model_validate(
        {"id": "second_read", "type": NodeType.SECOND_READ, "concepts": concepts}
    )
    classifier = ScriptedClassifier({"effusion": 0.9, "spot": 0.9})
    config = RunnerConfig(classifier_table=TWO_ROWS)
    return run_node(vocab, graph, node, state, make_backends(classifier=classifier), config=config)


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_second_read_supports_only_its_target_concepts(vocab: Vocabulary, graph: Graph) -> None:
    """One classifier call gives every label, but only the node's targets get support: a
    covered concept it does not target is left alone."""
    fluid = entry("f1", "PLEURAL_FLUID", A.PRESENT_DEFINITE, "pleura", Side.LEFT)
    spot = entry("s1", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    ran = _targeted_read(vocab, graph, state_with(ASSESSED, [fluid, spot]), ["PLEURAL_FLUID"])

    by_id = {e.entry_id: e for e in ran.state.evidence}
    assert [s.source for s in by_id["f1"].support] == [SupportSource.CLASSIFIER]
    assert by_id["s1"].support == []
    assert len(ran.ctx.calls) == 1


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_second_read_without_targets_adds_no_support(vocab: Vocabulary, graph: Graph) -> None:
    """The validator refuses such a node; if one runs anyway, it changes nothing."""
    fluid = entry("f1", "PLEURAL_FLUID", A.PRESENT_DEFINITE, "pleura", Side.LEFT)
    ran = _targeted_read(vocab, graph, state_with(ASSESSED, [fluid]), [])

    assert ran.state.evidence[0].support == []
