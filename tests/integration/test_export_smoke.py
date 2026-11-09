"""The report export refuses smoke-test runs unless explicitly asked (decision 0016 amendment
2026-11-10): a smoke test's outputs come from placeholder templates and must not be scored by
accident. When asked, the header says it is a smoke run."""

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.arms import SinglePassManifest, SinglePassStudy, SinglePassTracer, run_single_pass
from chestxpg.backends.scripted import ScriptedFreeTextVLM
from chestxpg.data.report_files import read_report_file
from chestxpg.enums import Arm, Split
from chestxpg.evaluation import EvaluationError
from chestxpg.evaluation.exports import export_generated
from chestxpg.tracing import SMOKE_TEST
from tests.conftest import REPO_ROOT
from tests.fakes.runs import scripted_run

pytestmark = pytest.mark.integrity

HASHES = [f"{n:064x}" for n in (1, 2)]


@pytest.fixture(scope="module")
def graph_smoke(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return scripted_run(
        tmp_path_factory.mktemp("runs"),
        HASHES,
        run_id="smoke-D",
        split=Split.SMOKE,
        config={SMOKE_TEST: True},
    )


@pytest.fixture(scope="module")
def single_pass_smoke(tmp_path_factory: pytest.TempPathFactory) -> Path:
    run_dir = tmp_path_factory.mktemp("runs") / "smoke-A"
    manifest = SinglePassManifest(
        run_id="smoke-A", arm=Arm.A, split=Split.SMOKE, config={SMOKE_TEST: True}
    )
    studies = [SinglePassStudy(study_id=h, image_ref=h) for h in HASHES]
    with SinglePassTracer(run_dir, manifest) as tracer:
        run_single_pass(studies, ScriptedFreeTextVLM(["Clear lungs."]), tracer)
    return run_dir


@pytest.mark.parametrize("which", ["graph_smoke", "single_pass_smoke"])
def test_a_smoke_run_is_refused(which: str, tmp_path: Path, request: pytest.FixtureRequest) -> None:
    run_dir = request.getfixturevalue(which)
    out = tmp_path / "generated.jsonl"

    with pytest.raises(EvaluationError, match="smoke"):
        export_generated(run_dir, out)
    assert not out.exists()


@pytest.mark.parametrize("which", ["graph_smoke", "single_pass_smoke"])
def test_an_allowed_smoke_run_is_marked_in_the_header(
    which: str, tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    run_dir = request.getfixturevalue(which)
    out = tmp_path / "generated.jsonl"

    export_generated(run_dir, out, allow_smoke=True)

    source = read_report_file(out, "generated").header.source
    assert source["split"] == "SMOKE"
    assert source["smoke_test"] is True


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "export_reports", REPO_ROOT / "scripts" / "export_reports.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_script_refuses_a_smoke_run_unless_asked(
    graph_smoke: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _script()
    script.REPO_ROOT = tmp_path / "repo"
    out = tmp_path / "generated.jsonl"

    assert script.main(["--run", str(graph_smoke), "--out", str(out)]) == 1
    assert "--allow-smoke" in capsys.readouterr().err
    assert script.main(["--run", str(graph_smoke), "--out", str(out), "--allow-smoke"]) == 0
    assert "SMOKE TEST" in capsys.readouterr().out
