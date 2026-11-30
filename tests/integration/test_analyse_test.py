"""scripts/analyse_test.py (decision 0026): the pre-registered TEST analysis on synthetic scores
(pre-registration A-0 v1.0 §6-§8). No real data: made-up study hashes and counts, and run logs
from the pilot runner's scripted backends."""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.tracing import load_run
from tests.conftest import REPO_ROOT
from tests.integration.test_run_pilot import KEY, Data

pytestmark = pytest.mark.integrity


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "analyse_test", REPO_ROOT / "scripts" / "analyse_test.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SCRIPT = _script()


def study(n: int) -> str:
    return hashlib.sha256(f"study {n}".encode()).hexdigest()


def green(errors: int, *, missed: int = 0, unparsed: bool = False) -> dict[str, Any]:
    false = errors - missed
    return {
        "significant_errors": None if unparsed else errors,
        "false_finding": None if unparsed else false,
        "missed_finding": None if unparsed else missed,
        "location_laterality": None if unparsed else 0,
        "severity": None if unparsed else 0,
        "unparsed": 1 if unparsed else 0,
    }


def rows(arm: str, values: dict[str, dict[str, Any]], evaluator: str = "green") -> list[str]:
    return [
        json.dumps({"study_hash": s, "evaluator": evaluator, "arm": arm, "version": "1",
                    "checkpoint_sha256": None, "simulated": False, "measures": m})
        for s, m in values.items()
    ]  # fmt: skip


def table(lines: list[str], tmp: Path) -> Any:
    path = tmp / "scores.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return SCRIPT.read_scores(path)


def scenario(
    tmp: Path, n: int = 80, d_errors: int = 1, b_errors: int = 3, **extra: list[str]
) -> Any:
    studies = [study(i) for i in range(n)]
    lines = (
        rows("D", {s: green(d_errors + i % 2, missed=1) for i, s in enumerate(studies)})
        + rows("B", {s: green(b_errors + i % 3, missed=2) for i, s in enumerate(studies)})
        + rows("A", {s: green(2) for s in studies})
        + rows("D", {s: {"primary.errors": 1} for s in studies}, "chexbert")
        + rows("B", {s: {"primary.errors": 2} for s in studies}, "chexbert")
        + rows("D", {s: {"radgraph_f1": 0.5} for s in studies}, "radgraph")
        + rows("B", {s: {"radgraph_f1": 0.3} for s in studies}, "radgraph")
    )
    for more in extra.values():
        lines += more
    return studies, table(lines, tmp)


def test_primary_supported_and_robust(tmp_path: Path) -> None:
    studies, scores = scenario(tmp_path)
    used, main = SCRIPT.primary(scores, 1, 500)
    assert used == sorted(studies)
    assert main["n"] == 80 and main["mean"] < 0 and main["supported"]
    robust = SCRIPT.robustness(scores, main, 1, 500)
    assert robust["verdict"] == "robust"


def test_evaluator_dependent_when_radgraph_disagrees(tmp_path: Path) -> None:
    studies = [study(i) for i in range(80)]
    worse = rows("D", {s: {"radgraph_f1": 0.1} for s in studies}, "radgraph")
    _, scores = scenario(tmp_path, radgraph=worse)  # later rows replace D's RadGraph scores
    _, main = SCRIPT.primary(scores, 1, 500)
    assert SCRIPT.robustness(scores, main, 1, 500)["verdict"] == "evaluator-dependent"


def test_chexbert_only_without_radgraph(tmp_path: Path) -> None:
    studies = [study(i) for i in range(60)]
    lines = (
        rows("D", {s: green(1) for s in studies})
        + rows("B", {s: green(3) for s in studies})
        + rows("D", {s: {"primary.errors": 1} for s in studies}, "chexbert")
        + rows("B", {s: {"primary.errors": 2} for s in studies}, "chexbert")
    )
    scores = table(lines, tmp_path)
    _, main = SCRIPT.primary(scores, 1, 200)
    robust = SCRIPT.robustness(scores, main, 1, 200)
    assert robust["radgraph"] is None and robust["verdict"] == "robust" and "note" in robust


def test_not_significant_needs_no_robustness_verdict(tmp_path: Path) -> None:
    studies = [study(i) for i in range(60)]
    lines = rows("D", {s: green(2 + i % 2) for i, s in enumerate(studies)}) + rows(
        "B", {s: green(3 - i % 2) for i, s in enumerate(studies)}
    )
    lines += rows("D", {s: {"primary.errors": 1} for s in studies}, "chexbert")
    lines += rows("B", {s: {"primary.errors": 1} for s in studies}, "chexbert")
    scores = table(lines, tmp_path)
    _, main = SCRIPT.primary(scores, 1, 500)
    assert not main["significant"] and not main["supported"]
    assert SCRIPT.robustness(scores, main, 1, 500)["verdict"].startswith("not applicable")


def test_unparsed_green_is_missing_not_zero(tmp_path: Path) -> None:
    studies = [study(i) for i in range(60)]
    d = {s: green(1, unparsed=(i < 10)) for i, s in enumerate(studies)}
    lines = rows("D", d) + rows("B", {s: green(3) for s in studies})
    scores = table(lines, tmp_path)
    used, main = SCRIPT.primary(scores, 1, 200)
    assert len(used) == 50 and main["mean"] == pytest.approx(-2)
    missing = SCRIPT.missing(scores, used, 1, 200)
    assert missing["unparsed"]["D"] == 10
    assert missing["pairs_lost"] == pytest.approx(10 / 60)
    assert missing["mean_imputed"]["n"] == 60


def test_trade_off_flags_a_holm_significant_increase(tmp_path: Path) -> None:
    """D: fewer misses, more false findings, fewer errors overall."""
    studies = [study(i) for i in range(80)]
    lines = rows("D", {s: green(2, missed=0) for s in studies}) + rows(
        "B", {s: green(3 + i % 2, missed=3 + i % 2) for i, s in enumerate(studies)}
    )
    scores = table(lines, tmp_path)
    used, main = SCRIPT.primary(scores, 1, 500)
    assert main["supported"]
    result = SCRIPT.trade_off(scores, used, main, 1, 500)
    assert result["trade_off"] and result["increased"] == ["false_finding"]
    assert result["h2_against_2"]
    assert result["categories"]["missed_finding"]["p_holm"] < 0.05


def test_matched_calls(tmp_path: Path) -> None:
    studies, scores = scenario(tmp_path)
    used, main = SCRIPT.primary(scores, 1, 300)
    close = {"D": {s: 9 for s in studies}, "B": {s: 9 for s in studies}}
    assert SCRIPT.matched_calls(scores, used, main, close, 1, 300)["run"] is False
    apart = {"D": {s: 9 for s in studies}, "B": {s: 11 if i < 40 else 10 for i, s in
                                                enumerate(studies)}}  # fmt: skip
    result = SCRIPT.matched_calls(scores, used, main, apart, 1, 300)
    assert result["run"] and result["matched_studies"] == 40 and result["estimable"] is False
    many = {"D": {s: 9 for s in studies}, "B": {s: 10 if i < 60 else 13 for i, s in
                                               enumerate(studies)}}  # fmt: skip
    result = SCRIPT.matched_calls(scores, used, main, many, 1, 300)
    assert result["estimable"] and result["matched_studies"] == 60
    assert result["disappears"] is False


def test_lexicon_swap(tmp_path: Path) -> None:
    studies, scores = scenario(tmp_path)
    swap_dir = tmp_path / "swap"
    swap_dir.mkdir()
    swapped = table(
        rows("D", {s: green(3 + i % 3, missed=2) for i, s in enumerate(studies)}), swap_dir
    )
    result = SCRIPT.lexicon_swap(scores, swapped, 1, 300)
    assert result["green"]["D-B_first"]["mean"] < 0
    assert result["green"]["phrasing_dependent"] is True
    assert result["chexbert"] is None  # no CheXbert scores of the re-rendered reports


def test_simulated_scores_are_refused(tmp_path: Path) -> None:
    row = {"study_hash": study(1), "evaluator": "green", "arm": "D", "version": "1",
           "checkpoint_sha256": None, "simulated": True, "measures": green(1)}  # fmt: skip
    line = json.dumps(row)
    path = tmp_path / "s.jsonl"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(SCRIPT.AnalysisError):
        SCRIPT.read_scores(path)


def test_end_to_end_with_run_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CHESTXPG_HASH_KEY", KEY)
    for variable in ("CHESTXPG_MANIFEST_DIR", "CHESTXPG_JPG_DIR"):
        monkeypatch.delenv(variable, raising=False)
    data = Data(tmp_path)
    assert data.main(data.args("--arms", "D,B")) == 0
    (d_run,) = data.runs("pilot-D-")
    (b_run,) = data.runs("pilot-B-")
    hashes = [s.study_hash for s in load_run(d_run).studies]
    lines = (
        rows("D", {s: green(1 + i) for i, s in enumerate(hashes)})
        + rows("B", {s: green(2 + 2 * i) for i, s in enumerate(hashes)})
        + rows("A", {s: green(2) for s in hashes})
        + rows("D", {s: {"primary.errors": 1} for s in hashes}, "chexbert")
        + rows("B", {s: {"primary.errors": 2} for s in hashes}, "chexbert")
    )
    scores = tmp_path / "scores.jsonl"
    scores.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = tmp_path / "analysis.json"
    code = SCRIPT.main(
        ["--scores", str(scores), "--run", f"D={d_run}", "--run", f"B={b_run}",
         "--manifest", str(data.manifests / "manifest_pilot.csv"), "--out", str(out),
         "--resamples", "200"]
    )  # fmt: skip
    assert code == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["primary"]["n"] == 2
    assert result["matched_calls"]["mean_calls"]["D"] > 0
    assert set(result["strata"]) <= {"normal", "abnormal"}
    shown = capsys.readouterr().out
    assert all(h not in shown for h in hashes)
    assert SCRIPT.main(["--scores", str(scores), "--out", str(out)]) == 2  # never overwrites
