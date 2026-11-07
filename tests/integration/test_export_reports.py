"""The report export from run logs (spec v0.7 B2.16, §6 step 5, §13 item 1; decision 0015): each
study's final report text, keyed by study hash, in a report file whose header labels it
machine-generated and names the run. scripts/export_reports.py writes it outside the
repository and prints counts only."""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data.report_files import MACHINE_GENERATED_NOTICE, ReportKind, read_report_file
from chestxpg.enums import Arm
from chestxpg.evaluation import EvaluationError
from chestxpg.evaluation.exports import generated_reports
from chestxpg.tracing import BACKEND_KIND, RunLog, load_run
from chestxpg.tracing.reader import LogProblem
from tests.conftest import REPO_ROOT
from tests.fakes.runs import scripted_run

pytestmark = pytest.mark.integrity

HASHES = [f"{n:064x}" for n in (3, 1, 2)]


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return scripted_run(tmp_path_factory.mktemp("runs"), HASHES)


@pytest.fixture(scope="module")
def run(run_dir: Path) -> RunLog:
    return load_run(run_dir)


# ---------------------------------------------------------------------------
# the library
# ---------------------------------------------------------------------------


def test_each_study_s_final_report_is_exported_by_hash(run: RunLog) -> None:
    header, texts = generated_reports(run)

    assert texts == {s.study_hash: s.final_state.report.text for s in run.studies}  # type: ignore[union-attr]
    assert set(texts) == set(HASHES)
    assert header.studies == 3


def test_the_header_labels_the_text_machine_generated_and_names_the_run(run: RunLog) -> None:
    header, _ = generated_reports(run)

    assert header.kind is ReportKind.GENERATED
    assert header.machine_generated is True
    assert header.notice == MACHINE_GENERATED_NOTICE
    assert header.label == "D"
    assert header.simulated is True  # scripted backends
    assert header.source["run_id"] == run.manifest.run_id
    assert header.source["graph_sha256"] == run.manifest.graph_sha256
    assert header.source["split"] == run.manifest.split.value
    assert header.source["empty_reports"] == 0


def _with_config(run: RunLog, config: dict[str, Any]) -> RunLog:
    return run.model_copy(update={"manifest": run.manifest.model_copy(update={"config": config})})


@pytest.mark.parametrize(("config", "simulated"), [({BACKEND_KIND: "model"}, False), ({}, None)])
def test_simulated_follows_the_manifest_s_backend_kind(
    run: RunLog, config: dict[str, Any], simulated: bool | None
) -> None:
    assert generated_reports(_with_config(run, config))[0].simulated is simulated


def _as_evolution_run(run: RunLog, numbers: list[int]) -> RunLog:
    studies = [
        s.model_copy(
            update={"final_state": s.final_state.model_copy(update={"arm": Arm.F, "run": n})}
        )
        for s, n in zip(run.studies, numbers, strict=True)
    ]
    manifest = run.manifest.model_copy(update={"arm": Arm.F})
    return run.model_copy(update={"manifest": manifest, "studies": studies})


def test_an_evolution_run_is_labelled_with_its_run_number(run: RunLog) -> None:
    assert generated_reports(_as_evolution_run(run, [2, 2, 2]))[0].label == "F2"


def test_an_evolution_log_mixing_run_numbers_is_refused(run: RunLog) -> None:
    with pytest.raises(EvaluationError, match="run number"):
        generated_reports(_as_evolution_run(run, [1, 2, 2]))


def test_an_empty_report_after_a_system_failure_is_exported_and_counted(run: RunLog) -> None:
    first, *rest = run.studies
    report = first.final_state.report
    assert report is not None
    empty = first.model_copy(
        update={
            "final_state": first.final_state.model_copy(
                update={"report": report.model_copy(update={"text": ""})}
            )
        }
    )
    header, texts = generated_reports(run.model_copy(update={"studies": [empty, *rest]}))

    assert texts[first.study_hash] == ""
    assert header.source["empty_reports"] == 1


@pytest.mark.parametrize("fault", ["repeated", "no_report", "problems", "no_studies"])
def test_an_incomplete_log_is_refused(run: RunLog, fault: str) -> None:
    first, *rest = run.studies
    if fault == "repeated":
        broken = run.model_copy(update={"studies": [first, first, *rest]})
    elif fault == "no_report":
        state = first.final_state.model_copy(update={"report": None})
        broken = run.model_copy(
            update={"studies": [first.model_copy(update={"final_state": state}), *rest]}
        )
    elif fault == "problems":
        problem = LogProblem(file="studies.jsonl", line=1, message="broken")
        broken = run.model_copy(update={"problems": [problem]})
    else:
        broken = run.model_copy(update={"studies": []})

    with pytest.raises(EvaluationError):
        generated_reports(broken)


# ---------------------------------------------------------------------------
# the script
# ---------------------------------------------------------------------------


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "export_reports", REPO_ROOT / "scripts" / "export_reports.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _main(tmp_path: Path, *args: str) -> int:
    script = _script()
    script.REPO_ROOT = tmp_path / "repo"
    (tmp_path / "repo").mkdir(exist_ok=True)
    code: int = script.main(list(args))
    return code


def test_the_script_writes_the_report_file_and_prints_counts_only(
    run_dir: Path, run: RunLog, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "generated.jsonl"

    assert _main(tmp_path, "--run", str(run_dir), "--out", str(out)) == 0

    read = read_report_file(out, "generated")
    assert read.texts == generated_reports(run)[1]
    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "studies exported: 3" in text and "SIMULATED" in text
    assert "No cardiomegaly" not in text
    assert not any(h in text for h in HASHES)
    assert str(tmp_path) not in text and run.manifest.run_id not in text


def test_the_header_line_says_machine_generated(run_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "generated.jsonl"
    _main(tmp_path, "--run", str(run_dir), "--out", str(out))

    header = json.loads(out.read_text(encoding="utf-8").split("\n")[0])

    assert header["machine_generated"] is True
    assert header["notice"] == MACHINE_GENERATED_NOTICE


@pytest.mark.parametrize("inside", ["generated.jsonl", "a/generated.jsonl", "../repo/g.jsonl"])
def test_an_output_inside_the_repository_is_refused_before_reading(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], inside: str
) -> None:
    repo = tmp_path / "repo"
    missing = str(tmp_path / "no-such-run")

    assert _main(tmp_path, "--run", missing, "--out", str(repo / inside)) == 2
    err = capsys.readouterr().err
    assert "repository" in err and "--run" not in err
    assert sorted(repo.iterdir()) == []


def test_the_real_repository_is_refused(tmp_path: Path) -> None:
    out = REPO_ROOT / "zz_generated.jsonl"

    code = _script().main(["--run", str(tmp_path / "none"), "--out", str(out)])

    assert code == 2
    assert not out.exists()


def test_an_existing_output_is_never_overwritten(run_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "generated.jsonl"
    out.write_text("earlier", encoding="utf-8")

    assert _main(tmp_path, "--run", str(run_dir), "--out", str(out)) == 1
    assert out.read_text(encoding="utf-8") == "earlier"


def test_a_missing_run_is_named_by_its_option(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "no-such-run"

    assert _main(tmp_path, "--run", str(missing), "--out", str(tmp_path / "g.jsonl")) == 1
    err = capsys.readouterr().err
    assert "--run" in err and str(tmp_path) not in err
