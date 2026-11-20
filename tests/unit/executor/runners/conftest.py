"""Helpers for runner unit tests: the 0009 backbone and validator fixture vocabulary
(with lexicon), a NodeContext per run, scripted model fakes."""

import json
from collections.abc import Callable
from itertools import count
from typing import Any

import pytest

from chestxpg.enums import Arm, Assertion, Outcome, RegionStatus, Side, Split, Zone
from chestxpg.executor import Backends, NodeContext, StudyInput
from chestxpg.executor.runners import RunnerConfig, standard_runners
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph, Node, NodeType
from chestxpg.state import EvidenceEntry, RegionState, State, Support
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR

VOCAB_PATH = FIXTURES_DIR / "vocab" / "validator.yaml"
BACKBONE = FIXTURES_DIR / "graphs" / "valid" / "backbone.json"
REGIONS = ["lung_right", "lung_left", "pleura", "heart"]
STUDY = StudyInput(study_id="s1", split=Split.DEV, arm=Arm.D, image_ref="img")

A = Assertion


@pytest.fixture(scope="session")
def vocab() -> Vocabulary:
    return load_vocabulary(VOCAB_PATH)


@pytest.fixture(scope="session")
def graph() -> Graph:
    return Graph.model_validate(json.loads(BACKBONE.read_text(encoding="utf-8")))


def node_of(graph: Graph, node_id: str) -> Node:
    (found,) = [n for n in graph.nodes if n.id == node_id]
    return found


def state_with(
    statuses: dict[str, RegionStatus] | None = None,
    evidence: list[EvidenceEntry] | None = None,
    **fields: Any,
) -> State:
    statuses = statuses or {}
    return State(
        study_id="s1",
        split=Split.DEV,
        arm=Arm.D,
        graph_id="backbone",
        vocabulary_version="v",
        image_ref="img",
        regions={r: RegionState(status=statuses.get(r, RegionStatus.PENDING)) for r in REGIONS},
        evidence=evidence or [],
        **fields,
    )


def entry(
    entry_id: str,
    concept: str,
    assertion: Assertion,
    region: str,
    side: Side,
    *,
    zone: Zone = Zone.NA,
    support: list[Support] | None = None,
    **fields: Any,
) -> EvidenceEntry:
    values: dict[str, Any] = {
        "entry_id": entry_id,
        "concept": concept,
        "assertion": assertion,
        "side": side,
        "zone": zone,
        "severity": "n/a",
        "region": region,
        "source_node": f"assess_{region}",
        "input": "full_image",
        "call_id": f"call-{entry_id}",
        "support": support or [],
    }
    values.update(fields)
    return EvidenceEntry(**values)


class Ran:
    """One runner visit: the context (calls, failures), new state and outcome."""

    def __init__(self, ctx: NodeContext, state: State, outcome: Outcome) -> None:
        self.ctx = ctx
        self.state = state
        self.outcome = outcome

    @property
    def failures(self) -> list[tuple[str, str]]:
        return [(code.value, detail) for code, detail in self.ctx.failures]

    @property
    def codes(self) -> list[str]:
        return [code for code, _ in self.failures]

    @property
    def causes(self) -> list[str | None]:
        """`FailureRecord.cause` per reported failure, in order (decision 0011)."""
        return [self.ctx.failure_causes.get(i) for i in range(len(self.ctx.failures))]

    @property
    def templates(self) -> list[str]:
        return [c.template_id for c in self.ctx.calls]


def run_node(
    vocab: Vocabulary,
    graph: Graph,
    node: Node,
    state: State,
    backends: Backends | None = None,
    *,
    config: RunnerConfig | None = None,
    calls_remaining: int = 40,
) -> Ran:
    ids = count(1)
    ctx = NodeContext(
        node=node,
        graph=graph,
        vocabulary=vocab,
        backends=backends or make_backends(),
        study=STUDY,
        step=len(state.path),
        calls_remaining=calls_remaining,
        new_call_id=lambda: f"c{next(ids)}",
    )
    factory = standard_runners(vocab, config).factories[node.type]
    new, outcome = factory(ctx).run(state)
    return Ran(ctx, new, outcome)


def finding(region: str, concept: str, assertion: str = "present_definite", **f: Any) -> dict:
    item = {"region": region, "concept": concept, "assertion": assertion, "side": "n/a"}
    item |= {"zone": "n/a"}  # severity is not asked (decision 0010 amendment 2026-11-20)
    item.update(f)
    return item


def yes_no(region: str, concept: str, answer: str = "absent") -> dict:
    return {"region": region, "concept": concept, "answer": answer}


def reply(findings: list[Any] | None = None, answers: list[Any] | None = None) -> dict:
    return {"findings": findings or [], "yes_no": answers or []}


def by_type(graph: Graph, node_type: NodeType) -> list[Node]:
    return [n for n in graph.nodes if n.type is node_type]


Factory = Callable[..., Any]
