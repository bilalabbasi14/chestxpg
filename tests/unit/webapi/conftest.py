"""Fixtures for the read-only reviewer API (decision 0013): two apps over two data sets.

- **seed**: the repository's graph registry (`graphs/`, read in place), the real vocabulary
  and template manifest, and a runs directory in tmp_path holding one demo run written by
  `scripts/demo_run.py`, a folder without a manifest and a stray file.
- **fixture**: a registry in tmp_path with validator fixture graphs (valid and invalid), the
  validator fixture vocabulary and template library, and runs written with scripted
  runners: a recovered rerun (two attempts, decisions in both), a copy without
  `steps.jsonl` and a copy whose decision records lack `attempt` (logs written before
  decision records carried it).

`chestxpg.webapi` is imported inside the fixtures, so the tests collect before it exists.
"""

import hashlib
import importlib.util
import json
import shutil
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from chestxpg.backends.scripted import ScriptedController, ScriptedGuidance
from chestxpg.data import TEST_HASH_KEY
from chestxpg.data import study_hash as keyed_study_hash
from chestxpg.enums import Arm, Split
from chestxpg.executor import ExecutorConfig, StudyInput, execute
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph, load_graph
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.tracing import BACKEND_KIND, BackendKind, JsonlTracer, RunManifest
from chestxpg.validation import DEFAULT_TEMPLATE_MANIFEST
from chestxpg.vocab import load_vocabulary
from tests.conftest import FIXTURES_DIR, REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.runners import ScriptedRunners, Visit
from tests.unit.executor.conftest import PLEURAL_FLUID
from tests.unit.tracing.conftest import counting_clock

API = "/api/v1"
SEED_GRAPHS_DIR = REPO_ROOT / DEFAULT_REGISTRY_DIR
FIXTURE_VOCAB = FIXTURES_DIR / "vocab" / "validator.yaml"
FIXTURE_TEMPLATES = FIXTURES_DIR / "graphs" / "templates.txt"
DEMO_SCENARIOS = [
    "normal",
    "effusion-left-indeterminate",
    "pneumothorax-side-unspecified",
    "consolidation-right-indeterminate",
    "cardiomegaly-probable",
]
DEMO_RUN = "demo-20261020T000000Z"
RERUN_RUN = "rerun"
NO_STEPS_RUN = "no-steps"
LEGACY_DECISIONS_RUN = "legacy-decisions"  # the rerun with `attempt` stripped from decisions
RERUN_STUDY = keyed_study_hash("rerun-study", TEST_HASH_KEY)
# Fixture registry: valid graphs, plus invalid ones with node locations and both B5 reasons.
FIXTURE_GRAPHS = {
    "backbone": "valid/backbone.json",
    "merged-lungs": "valid/merged_lungs.json",
    "split-pleura": "valid/split_pleura.json",
    "b3-zoom-after-verify": "invalid/B3_zoom_after_verify.json",
    "b5-cap-too-low": "invalid/B5_cap_too_low.json",
    "b5-placeholder-cap": "invalid/B5_placeholder_cap.json",
}


def study_hash(name: str) -> str:
    return keyed_study_hash(name, TEST_HASH_KEY)


def _demo_module() -> Any:
    spec = importlib.util.spec_from_file_location("demo_run", REPO_ROOT / "scripts" / "demo_run.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def seed_runs_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    runs = tmp_path_factory.mktemp("seed-runs")
    run_dir = _demo_module().run_demo(runs, clock=counting_clock(), code_version="test")
    assert run_dir.name == DEMO_RUN
    (runs / "no-manifest").mkdir()
    (runs / "no-manifest" / "calls.jsonl").write_bytes(b"")
    (runs / "stray.txt").write_bytes(b"not a run\n")
    return runs


def _rerun(run_dir: Path, graph: Graph) -> None:
    """Backbone, a probe chosen at decide_pleura, then assess_heart raises once: attempt 2
    repeats every decision (§5.2 rerun)."""
    vocab = load_vocabulary(FIXTURE_VOCAB)
    runners = ScriptedRunners(
        {
            "assess_pleura": [Visit(evidence=[PLEURAL_FLUID])],
            "assess_heart": [Visit(raises=RuntimeError("transient")), Visit()],
        }
    )
    manifest = RunManifest.for_run(
        run_id=RERUN_RUN,
        arm=Arm.D,
        split=Split.DEV,
        graph=graph,
        vocabulary=vocab,
        config={BACKEND_KIND: BackendKind.SCRIPTED.value},
        code_version="test",
    )
    with JsonlTracer(run_dir, manifest=manifest, clock=counting_clock()) as tracer:
        execute(
            graph,
            StudyInput(study_id=RERUN_STUDY, split=Split.DEV, arm=Arm.D, image_ref="none"),
            vocabulary=vocab,
            backends=make_backends(
                ScriptedGuidance(["Suggested action: probe_pleura"]),
                ScriptedController(["probe_pleura", "proceed"]),
            ),
            tracer=tracer,
            runners=runners.registry(),
            config=ExecutorConfig(run_id=RERUN_RUN),
        )


@pytest.fixture(scope="session")
def fixture_dirs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """(graphs dir, runs dir) for the fixture app."""
    graphs = tmp_path_factory.mktemp("fixture-graphs")
    registry = GraphRegistry(graphs)
    for graph_id, rel in FIXTURE_GRAPHS.items():
        graph = load_graph(FIXTURES_DIR / "graphs" / rel)
        assert graph.graph_id == graph_id
        registry.register(graph)
    runs = tmp_path_factory.mktemp("fixture-runs")
    _rerun(runs / RERUN_RUN, registry.get("backbone"))
    shutil.copytree(runs / RERUN_RUN, runs / NO_STEPS_RUN)
    (runs / NO_STEPS_RUN / "steps.jsonl").unlink()
    shutil.copytree(runs / RERUN_RUN, runs / LEGACY_DECISIONS_RUN)
    decisions = runs / LEGACY_DECISIONS_RUN / "decisions.jsonl"
    lines = [json.loads(line) for line in decisions.read_text(encoding="utf-8").splitlines()]
    assert all(line.pop("attempt") is not None for line in lines)
    decisions.write_bytes("".join(json.dumps(line) + "\n" for line in lines).encode("utf-8"))
    manifest = json.loads((runs / NO_STEPS_RUN / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["run_id"] == RERUN_RUN  # a copy: same records, its own folder name
    return graphs, runs


def _client(**settings: Any) -> Iterator[Any]:
    from fastapi.testclient import TestClient

    from chestxpg.webapi import Settings, create_app

    with TestClient(create_app(Settings(code_version="test", **settings))) as client:
        yield client


@pytest.fixture(scope="session")
def seed_client(seed_runs_dir: Path) -> Iterator[Any]:
    yield from _client(
        runs_dir=seed_runs_dir,
        graphs_dir=SEED_GRAPHS_DIR,
        vocabulary_path=SPEC_VOCAB_PATH,
        template_manifest_path=REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST,
        classifier_table_path=REPO_ROOT / "config" / "classifier_table.yaml",
    )


@pytest.fixture(scope="session")
def fixture_client(fixture_dirs: tuple[Path, Path]) -> Iterator[Any]:
    graphs, runs = fixture_dirs
    yield from _client(
        runs_dir=runs,
        graphs_dir=graphs,
        vocabulary_path=FIXTURE_VOCAB,
        template_manifest_path=FIXTURE_TEMPLATES,
        classifier_table_path=FIXTURES_DIR / "graphs" / "classifier_table.yaml",
    )


def get_json(client: Any, path: str, status: int = 200) -> Any:
    response = client.get(API + path)
    assert response.status_code == status, (path, response.status_code, response.text)
    return response.json()


def file_hashes(*roots: Path) -> dict[str, str]:
    """sha256 of every file under `roots` (relative path -> hash), directories included."""
    out: dict[str, str] = {}
    for root in roots:
        for path in sorted(root.rglob("*")):
            key = f"{root.name}/{path.relative_to(root).as_posix()}"
            out[key] = "<dir>" if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest()
    return out
