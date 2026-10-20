"""Executor test helpers. The graph is the validator's §4.4 backbone fixture
(tests/fixtures/graphs/valid/backbone.json) with the validator fixture vocabulary:

start -> quality -> assess_lung_right (-TRIGGERS-> zoom_lung_right) -> decide_lung_right
-> assess_lung_left -> decide_lung_left -> assess_pleura -> decide_pleura (-OPTION->
probe_pleura -> decide_pleura) -> assess_heart -> decide_heart -> verify -> generate
-> final -> end.
"""

import json
from typing import Any

import pytest

from chestxpg.backends.scripted import ScriptedController, ScriptedGuidance
from chestxpg.enums import Arm, Assertion, Side, Split, Zone
from chestxpg.executor import ExecutorConfig, StudyInput, execute
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph
from chestxpg.state import EvidenceEntry, State
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR
from tests.fakes.runners import ScriptedRunners
from tests.fakes.tracer import StepRecordingTracer

BACKBONE = FIXTURES_DIR / "graphs" / "valid" / "backbone.json"
VOCAB_PATH = FIXTURES_DIR / "vocab" / "validator.yaml"

BACKBONE_PATH = [
    "start",
    "quality",
    "assess_lung_right",
    "decide_lung_right",
    "assess_lung_left",
    "decide_lung_left",
    "assess_pleura",
    "decide_pleura",
    "assess_heart",
    "decide_heart",
    "verify",
    "generate",
    "final",
    "end",
]


@pytest.fixture(scope="session")
def vocab() -> Vocabulary:
    return load_vocabulary(VOCAB_PATH)


def graph_data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(BACKBONE.read_text(encoding="utf-8"))
    return data


def make_graph(data: dict[str, Any] | None = None) -> Graph:
    return Graph.model_validate(data if data is not None else graph_data())


def edge_of(data: dict[str, Any], source: str, target: str) -> dict[str, Any]:
    (found,) = [e for e in data["edges"] if e["source"] == source and e["target"] == target]
    return found


STUDY = StudyInput(study_id="study-1", split=Split.DEV, arm=Arm.D, image_ref="img-1")


def entry(
    entry_id: str, concept: str, assertion: Assertion, region: str, side: Side
) -> EvidenceEntry:
    return EvidenceEntry(
        entry_id=entry_id,
        concept=concept,
        assertion=assertion,
        side=side,
        zone=Zone.NA,
        severity="n/a",
        region=region,
        source_node=f"assess_{region}",
        input="full",
        call_id=f"call-{entry_id}",
    )


# evidence that makes the backbone's triggered ZOOM / advised PROBE admissible
AIR_LEAK_RIGHT = entry("air", "AIR_LEAK", Assertion.INDETERMINATE, "lung_right", Side.RIGHT)
PLEURAL_FLUID = entry("fluid", "PLEURAL_FLUID", Assertion.INDETERMINATE, "pleura", Side.LEFT)


class Run:
    """One execute() call with fakes, keeping every double for assertions."""

    def __init__(
        self,
        vocab: Vocabulary,
        graph: Graph | None = None,
        runners: ScriptedRunners | None = None,
        guidance: ScriptedGuidance | None = None,
        controller: ScriptedController | None = None,
        config: ExecutorConfig | None = None,
    ) -> None:
        self.graph = graph or make_graph()
        self.runners = runners or ScriptedRunners()
        self.guidance = guidance or ScriptedGuidance()
        self.controller = controller or ScriptedController()
        self.tracer = StepRecordingTracer()
        self.state: State = execute(
            self.graph,
            STUDY,
            vocabulary=vocab,
            backends=make_backends(self.guidance, self.controller),
            tracer=self.tracer,
            runners=self.runners.registry(),
            config=config,
        )

    @property
    def path(self) -> list[str]:
        return [s.node_id for s in self.state.path]

    @property
    def failure_codes(self) -> list[str]:
        return [f.code.value for f in self.state.failures]
