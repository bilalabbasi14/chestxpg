"""scripts/p2_gate_noise.py (P2; spec v0.8 §7.5, §12.2 cut 2; researcher decision 2026-11-25,
P2-design): per-study differences under null edits, the gate with cut 2's screen and
criterion 1's bootstrap bound, and the false-accept-versus-margin curve. Synthetic numbers."""

import importlib.util
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integrity


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "p2_gate_noise", REPO_ROOT / "scripts" / "p2_gate_noise.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


S = _script()
STUDIES = [f"{n:064x}" for n in range(800)]


def test_differences_are_zero_where_the_edit_did_not_run() -> None:
    incumbent = {s: 1 for s in STUDIES}
    edit = {STUDIES[0]: 0, STUDIES[1]: 3}
    d = S.differences(STUDIES, incumbent, edit)
    assert d[:3] == [-1, 2, 0] and sum(map(abs, d)) == 3


def test_differences_need_every_incumbent_score() -> None:
    with pytest.raises(S.Refused, match="miss 1 studies"):
        S.differences(STUDIES, {s: 0 for s in STUDIES[1:]}, {})


def test_the_bootstrap_bound() -> None:
    rng = random.Random(1)
    assert S.bootstrap_upper([0] * 400, rng) == 0.0
    assert S.bootstrap_upper([-1] * 400, rng) == -1.0
    # 40 of 400 at -1: mean -0.1; the upper bound sits above the mean and below 0
    d = [-1] * 40 + [0] * 360
    upper = S.bootstrap_upper(d, rng)
    assert -0.1 < upper < 0.0


def test_the_screen_rejects_a_draw_whose_first_hundred_do_not_improve() -> None:
    rng = random.Random(2)
    d = [0] * 100 + [-1] * 300
    assert S.gate(d, rng).screened_out
    assert not S.accepted(S.gate(d, rng), 0.0)
    better = [-1] * 400
    result = S.gate(better, rng)
    assert not result.screened_out and S.accepted(result, 0.5) and not S.accepted(result, 1.0)


def test_unchanged_outputs_are_never_accepted_and_give_margin_zero() -> None:
    result = S.curve([[0] * 800], 50, random.Random(3))
    assert all(r["accepted"] == 0 for r in result["rates"].values())
    assert result["margin"] == 0.0 and result["testable"]


def test_a_real_effect_is_accepted_at_small_margins() -> None:
    d = [-1] * 200 + [0] * 600  # a quarter of the studies improve by one error
    result = S.curve([d], 50, random.Random(4))
    assert result["rates"]["0.00"]["rate"] > 0.9
    assert result["rates"]["0.30"]["rate"] < result["rates"]["0.00"]["rate"]


def test_a_noisy_edit_needs_a_margin_and_can_make_rq1_untestable() -> None:
    rng = random.Random(5)
    d = [rng.choice([-2, -1, 0, 0, 1, 2]) for _ in STUDIES]
    result = S.curve([d], 200, random.Random(6))
    rates = [r["rate"] for r in result["rates"].values()]
    assert rates == sorted(rates, reverse=True)  # the rate falls as the margin grows
    if result["margin"] is None or result["margin"] > 0.10:
        assert not result["testable"]


def test_a_sample_smaller_than_a_val_draw_is_refused() -> None:
    with pytest.raises(S.Refused, match="fewer than a VAL draw"):
        S.curve([[0] * 399], 1, random.Random(7))


def _scores(folder: Path, errors: dict[str, int]) -> Path:
    folder.mkdir(parents=True)
    rows = [
        {"arm": "D", "study_hash": s, "evaluator": "chexbert", "measures": {"primary.errors": e}}
        for s, e in errors.items()
    ] + [{"arm": "D", "study_hash": s, "evaluator": "green", "measures": {}} for s in errors]
    (folder / "scores.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )
    return folder


def test_the_script_prints_rates_and_no_study_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        S, "read_manifest", lambda path: [SimpleNamespace(study_hash=s) for s in STUDIES]
    )
    incumbent = _scores(tmp_path / "inc", {s: 1 for s in STUDIES})
    edit = _scores(tmp_path / "e1", {STUDIES[0]: 0, STUDIES[1]: 2})
    args = ["--sample", str(tmp_path / "m.csv"), "--incumbent", str(incumbent)]
    assert S.main([*args, "--edit", str(edit), "--draws", "20", "--json"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["changed_studies"] == [2] and summary["gate_evaluations"] == 20
    assert S.main([*args, "--edit", str(edit), "--draws", "20"]) == 0
    out = capsys.readouterr().out
    assert "smallest margin" in out
    assert not any(s in out for s in STUDIES[:5])
