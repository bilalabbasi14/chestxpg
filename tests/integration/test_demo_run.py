"""The SIMULATED seed-graph demo run (scripts/demo_run.py; spec §14 M3; decisions 0007
amendment, 0011, 0012): every expected file, five fully covered studies, the scripted-backend
flag in manifest and summary, byte-identical reruns, the registered graph untouched."""

import hashlib
import importlib.util
import itertools
import json
import sys
from collections.abc import Callable
from functools import cache
from pathlib import Path
from types import ModuleType

import pytest

from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR
from chestxpg.tracing import BACKEND_KIND, BackendKind, load_run
from tests.conftest import REPO_ROOT
from tests.fakes.tracer import assert_replays
from tests.unit.tracing.conftest import counting_clock

pytestmark = pytest.mark.integrity

SCRIPT = REPO_ROOT / "scripts" / "demo_run.py"
SEED_FILE = REPO_ROOT / DEFAULT_REGISTRY_DIR / "seed-v0-draft.json"
INDEX_FILE = REPO_ROOT / DEFAULT_REGISTRY_DIR / "_index.json"
SCENARIOS = [
    "normal",
    "effusion-left-indeterminate",
    "pneumothorax-side-unspecified",
    "consolidation-right-indeterminate",
    "cardiomegaly-probable",
]


@cache
def demo() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo_run", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module by name
    spec.loader.exec_module(module)
    return module


def _timer() -> Callable[[], float]:
    """Deterministic executor clock: one second per reading."""
    ticks = itertools.count()
    return lambda: float(next(ticks))


def _run(out_root: Path) -> Path:
    run_dir: Path = demo().run_demo(
        out_root, clock=counting_clock(), timer=_timer(), code_version="test"
    )
    return run_dir


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _run(tmp_path_factory.mktemp("runs"))


def test_run_directory_is_named_from_the_clock(run_dir: Path) -> None:
    assert run_dir.name == "demo-20261020T000000Z"


def test_every_expected_file_exists(run_dir: Path) -> None:
    expected = {
        "manifest.json",
        "calls.jsonl",
        "studies.jsonl",
        "decisions.jsonl",
        "steps.jsonl",
        "summary.md",
        "summary.json",
        "README.md",
        "seed-v0-draft.md",
        *(f"trace-{name}.md" for name in SCENARIOS),
        *(f"report-{name}.txt" for name in SCENARIOS),
    }
    present = {p.name for p in run_dir.iterdir()}

    assert expected <= present, expected - present
    assert all((run_dir / name).stat().st_size > 0 for name in expected)


def test_summary_has_five_studies_with_full_region_coverage(run_dir: Path) -> None:
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    (group,) = summary["groups"]

    assert group["n_studies"] == 5
    assert group["region_coverage"]["value"] == 1.0
    assert summary["problems"] == []


def test_study_ids_are_hashed_scenario_names(run_dir: Path) -> None:
    run = load_run(run_dir)

    assert [s.study_hash for s in run.studies] == [
        hashlib.sha256(name.encode("utf-8")).hexdigest() for name in SCENARIOS
    ]


@pytest.mark.xfail(strict=True, reason="the study hash is not keyed yet")
def test_study_ids_are_the_keyed_hash_of_the_scenario_names(run_dir: Path) -> None:
    """The demo hashes with the fixed, documented test key, so its IDs never change by machine."""
    from chestxpg.data import TEST_HASH_KEY, study_hash

    assert [s.study_hash for s in load_run(run_dir).studies] == [
        study_hash(name, TEST_HASH_KEY) for name in SCENARIOS
    ]


def test_scripted_backends_are_recorded_in_manifest_and_summary(run_dir: Path) -> None:
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    markdown = (run_dir / "summary.md").read_text(encoding="utf-8")

    assert manifest["config"][BACKEND_KIND] == BackendKind.SCRIPTED.value
    assert manifest["config"]["demo_max_calls"] == 33
    assert summary["backend_kind"] == "scripted"
    assert "**SIMULATED (scripted backends)**" in markdown.splitlines()[2]


def test_readme_says_simulated_and_not_results(run_dir: Path) -> None:
    readme = (run_dir / "README.md").read_text(encoding="utf-8")

    assert "**SIMULATED RUN.**" in readme
    assert "does **not** produce results" in readme
    assert "no real images, no real models" in readme
    assert "demo-only" in readme


def test_overlays_have_no_trace_problems_and_reports_are_written(run_dir: Path) -> None:
    for name in SCENARIOS:
        assert "## Trace problems" not in (run_dir / f"trace-{name}.md").read_text("utf-8")
    assert (run_dir / "report-normal.txt").read_text("utf-8").startswith("No ")


def test_every_demo_study_replays_from_its_step_records(run_dir: Path) -> None:
    """Decision 0013 integrity rule, on the logs as written to disk."""
    run = load_run(run_dir)

    assert run.steps is not None
    assert_replays(run.steps, run.studies)


def test_two_runs_with_the_same_clock_are_byte_identical(tmp_path: Path) -> None:
    first, second = _run(tmp_path / "a"), _run(tmp_path / "b")

    def files(root: Path) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in sorted(root.iterdir())}

    assert files(first) == files(second)


def test_every_study_logs_wall_clock_time_from_the_executor_clock(tmp_path: Path) -> None:
    run_dir = demo().run_demo(tmp_path, clock=counting_clock(), timer=_timer(), code_version="t")
    studies = load_run(run_dir).studies

    assert len(studies) == len(SCENARIOS)
    assert all((s.totals.wall_clock_s or 0) > 0 for s in studies)


def test_registered_seed_graph_is_unchanged(tmp_path: Path) -> None:
    before = (_sha(SEED_FILE), _sha(INDEX_FILE))
    _run(tmp_path)

    assert (_sha(SEED_FILE), _sha(INDEX_FILE)) == before
    index = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
    (entry,) = [g for g in index["graphs"] if g["graph_id"] == "seed-v0-draft"]
    assert entry["status"] == "draft"
    assert json.loads(SEED_FILE.read_text("utf-8"))["budget"]["max_calls"] == "<set from P0>"


def test_command_line_writes_one_run_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert demo().main(["--out", str(tmp_path), "--code-version", "cli"]) == 0

    (run_dir,) = tmp_path.iterdir()
    assert run_dir.name.startswith("demo-") and run_dir.name.endswith("Z")
    assert "SIMULATED demo run written to" in capsys.readouterr().out
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["code_version"] == "cli"


def test_default_code_version_is_git_describe_or_unknown() -> None:
    version = demo().git_code_version()

    assert version == "unknown" or len(version) >= 7
