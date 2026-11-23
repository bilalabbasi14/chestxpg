"""scripts/export_references.py (decision 0015): the reference Findings of one manifest's studies,
written outside the repository, with the study-hash key of the M0 run. Prints counts only."""

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data import pipeline
from chestxpg.data.references import read_manifest
from chestxpg.data.report_files import read_report_file
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.mimic import SENTINEL, DataDirs, install_fixture

pytestmark = pytest.mark.integrity

RUN_KEY = "synthetic-run-key"
KEY_VARIABLE = "CHESTXPG_HASH_KEY"
REPORTS_VARIABLE = "CHESTXPG_REPORTS_DIR"


@pytest.fixture(autouse=True)
def _no_key_or_location(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(KEY_VARIABLE, raising=False)
    monkeypatch.delenv(REPORTS_VARIABLE, raising=False)


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "export_references", REPO_ROOT / "scripts" / "export_references.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _main(tmp_path: Path, *args: str) -> int:
    """The script with its repository root in the temporary directory."""
    script = _script()
    script.REPO_ROOT = tmp_path / "repo"
    code: int = script.main(list(args))
    return code


@pytest.fixture
def manifest(tmp_path: Path) -> tuple[DataDirs, Path]:
    dirs = install_fixture(tmp_path / "data")
    out = tmp_path / "manifests"
    pipeline.prepare(
        dirs.jpg,
        dirs.reports,
        out,
        load_vocabulary(SPEC_VOCAB_PATH),
        seed=7,
        hash_key=RUN_KEY.encode(),
        pilot_size=2,
        confirm_size=2,
    )
    (tmp_path / "repo").mkdir()
    return dirs, out / "manifest_test.csv"


def _args(dirs: DataDirs, manifest: Path, out: Path) -> list[str]:
    return ["--manifest", str(manifest), "--reports-dir", str(dirs.reports), "--out", str(out)]


def test_the_export_writes_the_manifest_s_studies(
    manifest: tuple[DataDirs, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    dirs, path = manifest
    monkeypatch.setenv(KEY_VARIABLE, RUN_KEY)
    out = tmp_path / "reference.jsonl"

    assert _main(tmp_path, *_args(dirs, path, out)) == 0

    read = read_report_file(out, "reference")
    assert set(read.texts) == {row.study_hash for row in read_manifest(path)}
    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert f"studies exported: {len(read.texts)}" in text
    assert SENTINEL not in text and str(tmp_path) not in text
    assert not any(h in text for h in read.texts)


def test_the_reports_directory_may_come_from_the_environment(
    manifest: tuple[DataDirs, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dirs, path = manifest
    monkeypatch.setenv(KEY_VARIABLE, RUN_KEY)
    monkeypatch.setenv(REPORTS_VARIABLE, str(dirs.reports))
    out = tmp_path / "reference.jsonl"

    assert _main(tmp_path, "--manifest", str(path), "--out", str(out)) == 0


@pytest.mark.parametrize("inside", ["reference.jsonl", "a/b/reference.jsonl", "../repo/r.jsonl"])
def test_an_output_inside_the_repository_is_refused_before_reading(
    manifest: tuple[DataDirs, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    inside: str,
) -> None:
    dirs, path = manifest
    repo = tmp_path / "repo"

    assert _main(tmp_path, *_args(dirs, path, repo / inside)) == 2  # no key needed to refuse
    assert "repository" in capsys.readouterr().err
    assert sorted(repo.iterdir()) == []


def test_the_real_repository_is_refused(tmp_path: Path) -> None:
    out = REPO_ROOT / "zz_references.jsonl"
    missing = str(tmp_path / "missing")

    code = _script().main(["--manifest", missing, "--reports-dir", missing, "--out", str(out)])

    assert code == 2
    assert not out.exists()


def test_without_a_key_the_script_stops(
    manifest: tuple[DataDirs, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dirs, path = manifest
    out = tmp_path / "reference.jsonl"

    assert _main(tmp_path, *_args(dirs, path, out)) == 2
    assert KEY_VARIABLE in capsys.readouterr().err
    assert not out.exists()


def test_the_wrong_key_is_refused(
    manifest: tuple[DataDirs, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    dirs, path = manifest
    monkeypatch.setenv(KEY_VARIABLE, "another-key")
    out = tmp_path / "reference.jsonl"

    assert _main(tmp_path, *_args(dirs, path, out)) == 1
    assert "does not match the key" in capsys.readouterr().err
    assert not out.exists()


def test_a_missing_reports_directory_is_named_by_its_option(
    manifest: tuple[DataDirs, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, path = manifest
    monkeypatch.setenv(KEY_VARIABLE, RUN_KEY)

    assert _main(tmp_path, "--manifest", str(path), "--out", str(tmp_path / "r.jsonl")) == 2
    assert "--reports-dir" in capsys.readouterr().err


def test_limit_exports_the_first_studies_and_prints_the_count(
    manifest: tuple[DataDirs, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    dirs, path = manifest
    monkeypatch.setenv(KEY_VARIABLE, RUN_KEY)
    out = tmp_path / "reference.jsonl"

    assert _main(tmp_path, *_args(dirs, path, out), "--limit", "1") == 0

    read = read_report_file(out, "reference")
    assert set(read.texts) == {read_manifest(path)[0].study_hash}
    assert "studies exported: 1" in capsys.readouterr().out


@pytest.mark.parametrize("limit", ["0", "-3", "two"])
def test_a_limit_that_is_not_a_positive_integer_is_refused(
    manifest: tuple[DataDirs, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    dirs, path = manifest
    monkeypatch.setenv(KEY_VARIABLE, RUN_KEY)
    out = tmp_path / "reference.jsonl"

    with pytest.raises(SystemExit) as caught:
        _main(tmp_path, *_args(dirs, path, out), "--limit", limit)
    assert caught.value.code == 2
    assert not out.exists()


@pytest.mark.xfail(strict=True, reason="export_references.py has no --offset yet")
def test_offset_and_limit_export_the_chosen_studies(
    manifest: tuple[DataDirs, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dirs, path = manifest
    monkeypatch.setenv(KEY_VARIABLE, RUN_KEY)
    out = tmp_path / "reference.jsonl"

    assert _main(tmp_path, *_args(dirs, path, out), "--offset", "1", "--limit", "1") == 0

    assert set(read_report_file(out, "reference").texts) == {read_manifest(path)[1].study_hash}
