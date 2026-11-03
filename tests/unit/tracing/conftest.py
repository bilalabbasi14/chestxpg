"""Builders for run-log tests (decision 0011). Region and concept IDs come from the
validator fixture vocabulary; the graph is the fixture backbone."""

import itertools
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from chestxpg.backends.types import DecodingParams
from chestxpg.data import TEST_HASH_KEY
from chestxpg.data import study_hash as keyed_study_hash
from chestxpg.enums import Arm, Outcome, Split
from chestxpg.graph import Graph
from chestxpg.state import State
from chestxpg.tracing import CallRecord, DecisionRecord, RunManifest, StudyRecord, StudyTotals
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR

VOCAB = load_vocabulary(FIXTURES_DIR / "vocab" / "validator.yaml")
GRAPH = Graph.model_validate(
    json.loads((FIXTURES_DIR / "graphs" / "valid" / "backbone.json").read_text(encoding="utf-8"))
)
RUN_ID = "run-1"


def study_hash(name: str) -> str:
    """Logs carry hashed study IDs only (§4.1); tests hash readable names."""
    return keyed_study_hash(name, TEST_HASH_KEY)


def counting_clock() -> Callable[[], str]:
    """Deterministic clock: one second per call."""
    ticks = itertools.count()
    return lambda: f"2026-10-20T00:00:{next(ticks):02d}Z"


@pytest.fixture
def clock() -> Callable[[], str]:
    return counting_clock()


@pytest.fixture(scope="session")
def vocab() -> Vocabulary:
    return VOCAB


def manifest(**overrides: Any) -> RunManifest:
    fields: dict[str, Any] = {
        "run_id": RUN_ID,
        "arm": Arm.D,
        "split": Split.DEV,
        "graph": GRAPH,
        "vocabulary": VOCAB,
        "config": {"time_limit_s": None},
        "code_version": "abc1234",
    }
    fields.update(overrides)
    return RunManifest.for_run(**fields)


def call(study: str, node_id: str = "assess_heart", **overrides: Any) -> CallRecord:
    fields: dict[str, Any] = {
        "run_id": RUN_ID,
        "arm": Arm.D,
        "split": Split.DEV,
        "graph_id": GRAPH.graph_id,
        "graph_hash": "g" * 64,
        "vocabulary_hash": VOCAB.sha256,
        "study_hash": study_hash(study),
        "node_id": node_id,
        "step": 1,
        "call_id": f"{study}-{node_id}",
        "template_id": "assess_region:heart",
        "template_hash": None,
        "input_hash": "i" * 64,
        "model_id": "fake-vlm",
        "model_revision": "r1",
        "quantisation": None,
        "decoding_params": DecodingParams(temperature=0.0, seed=7),
        "seed": 7,
        "raw_output": '{"findings": [], "yes_no": []}',
        "parsed_output": {"findings": [], "yes_no": []},
        "status": Outcome.OK,
        "tokens_in": 10,
        "tokens_out": 5,
        "latency_s": 1.0,
        "gpu_seconds": None,
    }
    fields.update(overrides)
    return CallRecord(**fields)


def decision(study: str, **overrides: Any) -> DecisionRecord:
    fields: dict[str, Any] = {
        "run_id": RUN_ID,
        "study_hash": study_hash(study),
        "step": 3,
        "decision_node": "decide_pleura",
        "admissible": ["probe_pleura", "proceed"],
        "guidance_input_hash": "h" * 64,
        "advice_text": "Prefer a repeated read. Suggested action: probe_pleura",
        "suggested_action": "probe_pleura",
        "chosen_action": "probe_pleura",
        "adherence": True,
        "discarded": False,
    }
    fields.update(overrides)
    return DecisionRecord(**fields)


def study(state: State, *, totals: StudyTotals | None = None, **overrides: Any) -> StudyRecord:
    fields: dict[str, Any] = {
        "run_id": RUN_ID,
        "study_hash": state.study_id,
        "arm": state.arm,
        "split": state.split,
        "graph_id": state.graph_id,
        "final_state": state,
        "path": state.path,
        "report_versions": state.report_versions,
        "final_check": state.report.final_check if state.report else None,
        "totals": totals
        or StudyTotals(calls=0, tokens_in=0, tokens_out=0, latency_s=0.0, gpu_seconds=None),
    }
    fields.update(overrides)
    return StudyRecord(**fields)


def bare_state(name: str, graph_id: str = GRAPH.graph_id) -> State:
    return State(
        study_id=study_hash(name),
        split=Split.DEV,
        arm=Arm.D,
        graph_id=graph_id,
        vocabulary_version="fixture",
    )


def run_files(run_dir: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(run_dir.iterdir()) if p.is_file()}
