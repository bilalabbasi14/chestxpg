"""Seeded POOL draws (spec v0.8 §8.4; decision 0014 amendment 2026-11-25): one study per
patient, seeded patient order, earlier draws' patients excluded, never a silent reduction,
never a replaced file, and counts only on screen."""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data import DataFileError, pipeline
from chestxpg.data.draws import draw_sample
from chestxpg.data.references import read_manifest
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.mimic import install_fixture

pytestmark = pytest.mark.integrity

KEY = "synthetic-draw-key"
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)


@pytest.fixture
def manifests(tmp_path: Path) -> Path:
    dirs = install_fixture(tmp_path / "data")
    out = tmp_path / "manifests"
    pipeline.prepare(
        dirs.jpg, dirs.reports, out, VOCAB, seed=5, hash_key=KEY.encode(),
        pilot_size=2, confirm_size=2,
    )  # fmt: skip
    return out


def _pool(manifests: Path) -> Path:
    return manifests / "manifest_pool.csv"


def _patients(manifests: Path) -> int:
    return len({r.subject_id for r in read_manifest(_pool(manifests))})


def test_a_draw_is_one_study_per_patient_in_the_manifest_format(manifests: Path) -> None:
    size = _patients(manifests)
    draw = draw_sample(_pool(manifests), manifests, "p2", KEY.encode(), seed=1, size=size)
    rows = read_manifest(manifests / "manifest_p2.csv")  # the strict reader accepts it
    assert draw.studies == len(rows) == size
    assert len({r.subject_id for r in rows}) == size
    pool = {r.study_id: r for r in read_manifest(_pool(manifests))}
    assert all(pool[r.study_id] == r for r in rows)
    images = (manifests / "images_p2.txt").read_text(encoding="utf-8").splitlines()
    assert images == [r.image_path for r in rows]
    record = json.loads((manifests / "draw_p2.json").read_text(encoding="utf-8"))
    assert (record["seed"], record["size"], record["source"]) == (1, size, "manifest_pool.csv")


def test_the_draw_depends_on_the_seed_only(manifests: Path, tmp_path: Path) -> None:
    size = max(1, _patients(manifests) - 1)
    draw_sample(_pool(manifests), tmp_path / "a", "x", KEY.encode(), seed=1, size=size)
    draw_sample(_pool(manifests), tmp_path / "b", "x", KEY.encode(), seed=1, size=size)
    first = (tmp_path / "a" / "manifest_x.csv").read_bytes()
    assert first == (tmp_path / "b" / "manifest_x.csv").read_bytes()


def test_earlier_draws_patients_are_excluded(manifests: Path) -> None:
    total = _patients(manifests)
    if total < 2:
        pytest.skip("the fixture's POOL has one patient")
    draw_sample(_pool(manifests), manifests, "first", KEY.encode(), seed=1, size=1)
    draw_sample(
        _pool(manifests), manifests, "second", KEY.encode(), seed=2, size=total - 1,
        exclude=[manifests / "manifest_first.csv"],
    )  # fmt: skip
    first = {r.subject_id for r in read_manifest(manifests / "manifest_first.csv")}
    second = {r.subject_id for r in read_manifest(manifests / "manifest_second.csv")}
    assert first and second and not first & second


def test_too_few_patients_is_an_error_never_a_smaller_draw(manifests: Path) -> None:
    with pytest.raises(DataFileError, match="fewer than"):
        draw_sample(
            _pool(manifests), manifests, "big", KEY.encode(), seed=1,
            size=_patients(manifests) + 1,
        )  # fmt: skip
    assert not (manifests / "manifest_big.csv").exists()


def test_an_existing_draw_is_never_replaced(manifests: Path) -> None:
    draw_sample(_pool(manifests), manifests, "p2", KEY.encode(), seed=1, size=1)
    with pytest.raises(DataFileError, match="already exists"):
        draw_sample(_pool(manifests), manifests, "p2", KEY.encode(), seed=2, size=1)


def test_a_wrong_key_is_refused(manifests: Path) -> None:
    with pytest.raises(DataFileError, match="does not match the key"):
        draw_sample(_pool(manifests), manifests, "p2", b"another", seed=1, size=1)


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "draw_pool", REPO_ROOT / "scripts" / "draw_pool.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_script_prints_counts_only(
    manifests: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CHESTXPG_HASH_KEY", KEY)
    args = ["--name", "p2", "--seed", "1", "--size", "1", "--manifest-dir", str(manifests)]
    assert _script().main(args) == 0
    out = capsys.readouterr().out
    assert "draw p2: 1 studies" in out
    for row in read_manifest(_pool(manifests)):
        assert row.study_id not in out and row.subject_id not in out
