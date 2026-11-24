"""Run -> export -> score, end to end on synthetic data (decision 0015): the M0 manifests of the
synthetic MIMIC-CXR fixture, a SIMULATED run of the seed graph on the TEST manifest's study
hashes, the report export from its logs, the reference export from the manifest, and the
scoring script on both files. The evaluator models are stubs."""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data import pipeline
from chestxpg.data.references import read_manifest
from chestxpg.data.report_files import read_report_file
from chestxpg.evaluation import (
    LabelTables,
    StubCheXbertModel,
    StubGreenModel,
    StubRadGraphModel,
    checkpoint_sha256,
)
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.mimic import SENTINEL, install_fixture
from tests.fakes.runs import scripted_run

pytestmark = pytest.mark.integrity

RUN_KEY = "synthetic-run-key"
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)


def _script(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _main(name: str, repo: Path, args: list[str], **attributes: Any) -> int:
    script = _script(name)
    script.REPO_ROOT = repo
    for key, value in attributes.items():
        setattr(script, key, value)
    code: int = script.main(args)
    return code


def test_a_run_is_exported_and_scored_against_its_manifest_s_references(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    exports = tmp_path / "exports"
    exports.mkdir()
    dirs = install_fixture(tmp_path / "data")
    pipeline.prepare(
        dirs.jpg,
        dirs.reports,
        tmp_path / "manifests",
        VOCAB,
        seed=11,
        hash_key=RUN_KEY.encode(),
        pilot_size=2,
        confirm_size=2,
    )
    manifest = tmp_path / "manifests" / "manifest_test.csv"
    hashes = [row.study_hash for row in read_manifest(manifest)]

    # run
    run_dir = scripted_run(tmp_path / "runs", hashes)

    # export
    generated = exports / "generated_D.jsonl"
    assert _main("export_reports", repo, ["--run", str(run_dir), "--out", str(generated)]) == 0
    monkeypatch.setenv("CHESTXPG_HASH_KEY", RUN_KEY)
    reference = exports / "reference.jsonl"
    args = [
        "--manifest",
        str(manifest),
        "--reports-dir",
        str(dirs.reports),
        "--out",
        str(reference),
    ]
    assert _main("export_references", repo, args) == 0

    # score
    models = tmp_path / "models"
    (models / "bert").mkdir(parents=True)
    (models / "bert" / "vocab.txt").write_bytes(b"synthetic")
    for name in ("chexbert.pth", "radgraph.th", "green.bin"):
        (models / name).write_bytes(name.encode())
    tables = LabelTables.from_vocabulary(VOCAB)
    stubs = {
        "chexbert": lambda *a, **k: StubCheXbertModel({}, tables.all_labels),
        "radgraph": lambda *a, **k: StubRadGraphModel({}),
        "green": lambda *a, **k: StubGreenModel({}),
    }
    out = tmp_path / "scores"
    args = [
        "--generated", str(generated),
        "--reference", str(reference),
        "--out", str(out),
        "--chexbert-checkpoint", str(models / "chexbert.pth"),
        "--chexbert-revision", "rev",
        "--chexbert-sha256", checkpoint_sha256(models / "chexbert.pth"),
        "--chexbert-bert-dir", str(models / "bert"),
        "--chexbert-bert-revision", "rev",
        "--chexbert-bert-sha256", checkpoint_sha256(models / "bert"),
        "--radgraph-checkpoint", str(models / "radgraph.th"),
        "--radgraph-revision", "1.0.0",
        "--radgraph-sha256", checkpoint_sha256(models / "radgraph.th"),
        "--radgraph-bert-dir", str(models / "bert"),
        "--radgraph-bert-revision", "rev",
        "--radgraph-bert-sha256", checkpoint_sha256(models / "bert"),
        "--green-model", str(models / "green.bin"),
        "--green-revision", "rev",
        "--green-sha256", checkpoint_sha256(models / "green.bin"),
    ]  # fmt: skip
    assert _main("score_reports", repo, args, LOADERS=stubs) == 0

    # the scores cover every manifest study, for the run's arm, by every evaluator
    scores = [json.loads(line) for line in (out / "scores.jsonl").read_text("utf-8").splitlines()]
    assert {s["study_hash"] for s in scores} == set(hashes)
    assert {(s["arm"], s["evaluator"]) for s in scores} == {
        ("D", "chexbert"),
        ("D", "radgraph"),
        ("D", "green"),
    }
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["simulated"] is True  # a scripted run, and stub models
    assert summary["studies"] == len(hashes)
    assert summary["green"]["complete_case_studies"] == len(hashes)
    assert summary["inputs"]["generated"]["D"]["header"]["machine_generated"] is True
    assert summary["inputs"]["generated"]["D"]["header"]["source"]["run_id"] == run_dir.name

    # the exports hold the texts; nothing after them does, and nothing printed did
    assert any(SENTINEL in t for t in read_report_file(reference, "reference").texts.values())
    assert read_report_file(generated, "generated").texts.keys() == set(hashes)
    for path in out.iterdir():
        assert SENTINEL not in path.read_text(encoding="utf-8")
    printed = capsys.readouterr()
    assert SENTINEL not in printed.out + printed.err
    assert not any(h in printed.out + printed.err for h in hashes)
