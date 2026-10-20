"""`python -m chestxpg.tracing summarize <run_dir> [--vocab PATH]` (spec §12.3; decision 0011)."""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

from chestxpg.tracing import JsonlTracer
from tests.conftest import FIXTURES_DIR
from tests.unit.tracing.conftest import bare_state, counting_clock, manifest, study

pytestmark = pytest.mark.xfail(strict=True, reason="CLI is implemented in a later commit")

VALIDATOR_VOCAB = FIXTURES_DIR / "vocab" / "validator.yaml"


def _main(argv: list[str]) -> int:
    code: int = importlib.import_module("chestxpg.tracing.__main__").main(argv)
    return code


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    path = tmp_path / "run"
    with JsonlTracer(path, manifest=manifest(), clock=counting_clock()) as tracer:
        tracer.log_study(study(bare_state("s1")))
    return path


def test_summarize_writes_summary_files_and_prints_markdown(
    run_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _main(["summarize", str(run_dir)]) == 0

    assert (run_dir / "summary.json").is_file()
    assert (run_dir / "summary.md").is_file()
    assert capsys.readouterr().out == (run_dir / "summary.md").read_text(encoding="utf-8")


def test_summarize_with_matching_vocabulary(run_dir: Path) -> None:
    assert _main(["summarize", str(run_dir), "--vocab", str(VALIDATOR_VOCAB)]) == 0


def test_vocabulary_hash_mismatch_exits_non_zero(
    run_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = FIXTURES_DIR / "vocab" / "valid_minimal.yaml"

    assert _main(["summarize", str(run_dir), "--vocab", str(other)]) == 2
    assert "vocabulary_mismatch" in capsys.readouterr().err


def test_missing_run_exits_non_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _main(["summarize", str(tmp_path / "nothing")]) == 2
    assert "manifest_missing" in capsys.readouterr().err


def test_module_entry_point_runs(run_dir: Path) -> None:
    done = subprocess.run(
        [sys.executable, "-m", "chestxpg.tracing", "summarize", str(run_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "run-1 / D / backbone" in done.stdout
