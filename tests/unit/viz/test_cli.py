"""`python -m chestxpg.viz <graph.json> --out <file.md> [--trace <run_dir> --study <hash>]`
and `python -m chestxpg.viz diff <old.json> <new.json> --out <file.md>` (spec §14 M3)."""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import FIXTURES_DIR
from tests.unit.viz.conftest import graph

pytestmark = pytest.mark.xfail(strict=True, reason="CLI is implemented in a later commit")

BACKBONE = FIXTURES_DIR / "graphs" / "valid" / "backbone.json"
VERIFIER_V2 = FIXTURES_DIR / "graphs" / "valid" / "verifier_v2.json"


def _main(argv: list[str]) -> int:
    code: int = importlib.import_module("chestxpg.viz.__main__").main(argv)
    return code


def test_ci_render_command_shape(tmp_path: Path) -> None:
    """The CI render job runs exactly: python -m chestxpg.viz <graph.json> --out <file.md>."""
    out = tmp_path / "build" / "backbone.md"
    out.parent.mkdir()
    done = subprocess.run(
        [sys.executable, "-m", "chestxpg.viz", str(BACKBONE), "--out", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    from chestxpg.viz import render

    assert out.read_bytes() == render(graph("backbone"), "markdown").encode("utf-8")


def test_render_to_stdout_without_out(capsys: pytest.CaptureFixture[str]) -> None:
    assert _main([str(BACKBONE)]) == 0
    assert capsys.readouterr().out.startswith("# Graph backbone")


def test_diff_subcommand(tmp_path: Path) -> None:
    out = tmp_path / "diff.md"

    assert _main(["diff", str(BACKBONE), str(VERIFIER_V2), "--out", str(out)]) == 0
    assert "## Nodes changed" in out.read_text(encoding="utf-8")


def test_trace_overlay_from_a_run_directory(tmp_path: Path) -> None:
    from chestxpg.enums import Arm, Split
    from chestxpg.tracing import JsonlTracer, RunManifest
    from tests.unit.tracing.conftest import VOCAB, bare_state, counting_clock, study

    run_dir = tmp_path / "run"
    record = study(bare_state("s1"))
    manifest = RunManifest.for_run(
        run_id="run-1", arm=Arm.D, split=Split.DEV, graph=graph("backbone"), vocabulary=VOCAB
    )
    with JsonlTracer(run_dir, manifest=manifest, clock=counting_clock()) as tracer:
        tracer.log_study(record)
    out = tmp_path / "trace.md"

    argv = [str(BACKBONE), "--out", str(out), "--trace", str(run_dir), "--study", record.study_hash]
    assert _main(argv) == 0
    assert "## Trace" in out.read_text(encoding="utf-8")
    assert _main([str(BACKBONE), "--trace", str(run_dir), "--study", "0" * 64]) == 2
    assert _main([str(BACKBONE), "--trace", str(run_dir)]) == 2  # --study is required


@pytest.mark.parametrize(
    "argv",
    [
        ["missing.json", "--out", "x.md"],
        ["diff", "missing.json", str(BACKBONE)],
        [str(FIXTURES_DIR / "graphs" / "invalid" / "B1_invalid_json.json")],
    ],
)
def test_bad_paths_exit_non_zero(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert _main(argv) == 2
    assert "error:" in capsys.readouterr().err
