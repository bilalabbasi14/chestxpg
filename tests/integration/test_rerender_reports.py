"""scripts/rerender_reports.py (decision 0027): arm D's final reports re-rendered from the logged
evidence with the second lexicon; the vocabulary's own lexicon must give back every logged
report. Synthetic data only: the pilot runner's scripted backends on the M0 fixture."""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data.report_files import read_report_file
from chestxpg.tracing import load_run
from chestxpg.vocab import load_lexicon
from tests.conftest import REPO_ROOT
from tests.integration.test_run_pilot import KEY, VOCAB, Data, OneImageDiffers

pytestmark = pytest.mark.integrity

SECOND = REPO_ROOT / "config" / "lexicon_second.yaml"


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "rerender_reports", REPO_ROOT / "scripts" / "rerender_reports.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SCRIPT = _script()


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CHESTXPG_HASH_KEY", KEY)
    for variable in ("CHESTXPG_MANIFEST_DIR", "CHESTXPG_JPG_DIR"):
        monkeypatch.delenv(variable, raising=False)
    data = Data(tmp_path)
    image = data.image_ref(0)
    data.factory = lambda *_: OneImageDiffers(image)  # one study with cardiomegaly
    assert data.main(data.args("--arms", "D")) == 0
    (run_dir,) = data.runs("pilot-D-")
    return run_dir


def test_the_first_lexicon_gives_back_every_logged_report(run: Path) -> None:
    for record in load_run(run).studies:
        state = record.final_state
        assert state.report is not None
        assert SCRIPT.rerender(state, VOCAB, VOCAB) == state.report.text


def test_the_second_lexicon_changes_wording_only(run: Path) -> None:
    other = VOCAB.with_lexicon(load_lexicon(SECOND))
    texts, source = SCRIPT.rerender_runs([run], VOCAB, other)
    logged = {r.study_hash: r.final_state.report for r in load_run(run).studies}
    assert texts.keys() == logged.keys()
    for study, text in texts.items():
        report = logged[study]
        assert report is not None
        assert text != report.text  # every scripted report states a negative
        assert "No evidence of" in text
    assert any("Cardiomegaly is present." in t for t in texts.values())
    assert source["arm"] == "D" and source["runs"] == 1


def test_the_report_file_is_written_for_scoring(run: Path, tmp_path: Path) -> None:
    out = tmp_path / "d_second.jsonl"
    assert SCRIPT.main(["--run", str(run), "--out", str(out)]) == 0
    written = read_report_file(out, "generated")
    assert written.header.label == "D"
    assert written.header.machine_generated
    assert written.header.simulated is True  # scripted backends
    assert written.header.source["lexicon"] == "lexicon_second.yaml"
    assert len(written.texts) == len(load_run(run).studies)
    assert SCRIPT.main(["--run", str(run), "--out", str(out)]) == 2  # never overwritten


def test_a_report_the_renderer_did_not_write_is_refused(run: Path, tmp_path: Path) -> None:
    """A tampered final report: the identity check fails and nothing is written."""
    studies = run / "studies.jsonl"
    lines = studies.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    report = first["final_state"]["report"]
    report["sentences"][0]["text"] = "Something the renderer never wrote."
    report["text"] = " ".join(s["text"] for s in report["sentences"])
    studies.write_text("\n".join([json.dumps(first), *lines[1:]]) + "\n", encoding="utf-8")
    out = tmp_path / "x.jsonl"
    assert SCRIPT.main(["--run", str(run), "--out", str(out)]) == 2
    assert not out.exists()


def test_output_inside_the_repository_is_refused(run: Path) -> None:
    assert SCRIPT.main(["--run", str(run), "--out", str(REPO_ROOT / "x.jsonl")]) == 2
