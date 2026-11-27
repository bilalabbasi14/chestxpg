"""The refiner dry run (spec v0.8 §14 M7; decision 0024): on a scripted seed-v1 PILOT run of
the synthetic fixture, with a fake engine giving the refiner's replies."""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.graph import load_graph
from chestxpg.tracing import load_run
from tests.conftest import REPO_ROOT
from tests.fakes.engines import FakeEngine
from tests.integration.test_run_pilot import KEY, Data

VALID_SET = {
    "operations": [
        {"op": "update_edge", "source": "decide_heart", "target": "second_read_heart",
         "relation": "OPTION", "fields": {"pitfalls": "Run the classifier check only once."}}
    ],
    "rationale": "clarify",
}  # fmt: skip
GUARD_FAIL = {"operations": [{"op": "delete_node", "id": "end"}], "rationale": "x"}
INVALID = {"operations": [{"op": "delete_node", "id": "assess_heart"}], "rationale": "x"}


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "refiner_dry_run", REPO_ROOT / "scripts" / "refiner_dry_run.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Data, Path, Path]:
    monkeypatch.setenv("CHESTXPG_HASH_KEY", KEY)
    for variable in ("CHESTXPG_MANIFEST_DIR", "CHESTXPG_JPG_DIR"):
        monkeypatch.delenv(variable, raising=False)
    data = Data(tmp_path)
    assert data.main(data.args("--arms", "D")) == 0
    (run_dir,) = data.runs("pilot-D-")
    scores = tmp_path / "scores"
    scores.mkdir()
    rows = [
        {"evaluator": "chexbert", "study_hash": s.study_hash,
         "measures": {"primary.missed_findings.Cardiomegaly": 1}}
        for s in load_run(run_dir).studies
    ]  # fmt: skip
    (scores / "scores.jsonl").write_text("\n".join(json.dumps(r) for r in rows), "utf-8")
    config = yaml.safe_load(data.config.read_text(encoding="utf-8")) | {"refiner": "vlm"}
    data.config.write_text(yaml.safe_dump(config), encoding="utf-8")
    return data, run_dir, scores


def dry_run(setup: tuple[Data, Path, Path], replies: list[str], *extra: str) -> tuple[int, Path]:
    data, run_dir, scores = setup
    script = _script()
    engines: list[FakeEngine] = []

    def loader(model: Any) -> FakeEngine:
        engines.append(FakeEngine(model, replies))
        return engines[-1]

    script.ENGINE_LOADER = loader
    out = data.tmp / "dry"
    code: int = script.main(
        ["--config", str(data.config), "--run", str(run_dir), "--scores", str(scores),
         "--out", str(out), *extra]
    )  # fmt: skip
    return code, out


def test_rounds_their_outcomes_and_the_m7_criterion(
    setup: tuple[Data, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    replies = [json.dumps(VALID_SET), json.dumps(GUARD_FAIL), "not json", "no", "nope",
               json.dumps(INVALID)]  # fmt: skip
    code, out = dry_run(setup, replies, "--rounds", "4")
    assert code == 0
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["outcomes"] == {
        "valid": 1, "guard:fixed_node": 1, "refiner_failed": 1, "invalid:B1,B2": 1,
    }  # fmt: skip
    assert summary["valid"] == 1 and summary["m7_pass"] is False
    rounds = [json.loads(line) for line in (out / "rounds.jsonl").read_text().splitlines()]
    assert [r["outcome"] for r in rounds][:3] == ["valid", "guard:fixed_node", "refiner_failed"]
    assert len(rounds[2]["attempts"]) == 3
    (candidate,) = (out / "candidates").iterdir()
    graph = load_graph(candidate)
    assert (graph.graph_id, graph.parent_id) == ("seed-v1-dry1", "seed-v1")
    printed = capsys.readouterr().out
    assert "valid sets: 1 (25%)" in printed
    for study in load_run(setup[1]).studies:
        assert study.study_hash not in printed


def test_later_rounds_see_earlier_sets_in_the_memory(setup: tuple[Data, Path, Path]) -> None:
    prompts: list[str] = []

    def reply(prompt: str, images: list[Any]) -> str:
        prompts.append(prompt)
        return json.dumps(VALID_SET)

    code, _ = dry_run(setup, [reply], "--rounds", "2")  # type: ignore[list-item]
    assert code == 0
    assert "None yet." in prompts[0]
    assert "not gated (dry run)" in prompts[1]


def test_needs_a_seed_v1_pilot_run_and_a_new_out_dir(
    setup: tuple[Data, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    data, _, _ = setup
    (data.tmp / "dry").mkdir()
    (data.tmp / "dry" / "x").write_text("x", encoding="utf-8")
    code, _ = dry_run(setup, ["{}"])
    assert code == 2
    assert "--out already holds files" in capsys.readouterr().err
