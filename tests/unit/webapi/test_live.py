"""Live mode on scripted backends (decision 0013 amendment 2026-12-08): a run starts from the
request handler and the executor thread posts its events to the server's event loop. A
scripted run pauses after each step so the page can follow it (amendment 2026-12-09)."""

import importlib.util
import json
import sys
import time
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from chestxpg.validation import DEFAULT_TEMPLATE_MANIFEST
from chestxpg.webapi.live import SCENARIOS
from chestxpg.webapi.settings import DEFAULT_LIVE_STEP_DELAY_S, Settings
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.unit.webapi.conftest import API, SEED_GRAPHS_DIR, _client

FINISHED = {"completed", "error", "cancelled"}


def _live_client(runs: Path, step_delay_s: float) -> Iterator[Any]:
    yield from _client(
        runs_dir=runs,
        graphs_dir=SEED_GRAPHS_DIR,
        vocabulary_path=SPEC_VOCAB_PATH,
        template_manifest_path=REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST,
        classifier_table_path=REPO_ROOT / "config" / "classifier_table.yaml",
        live_mode=True,
        live_step_delay_s=step_delay_s,
    )


@pytest.fixture(scope="module")
def live_client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    yield from _live_client(tmp_path_factory.mktemp("live-runs"), step_delay_s=0.0)


def wait_for_end(client: Any, run_id: str, timeout_s: float = 60.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        info: dict[str, Any] = client.get(f"{API}/live/run/{run_id}").json()
        if info["status"] in FINISHED:
            return info
        time.sleep(0.1)
    raise AssertionError(f"live run {run_id} did not finish in {timeout_s} s")


def test_a_scripted_live_run_starts(live_client: Any) -> None:
    response = live_client.post(f"{API}/live/run", json={"scenario": "effusion"})
    assert response.status_code == 200, response.text
    info = response.json()
    assert info["backend_type"] == "scripted"
    end = wait_for_end(live_client, info["run_id"])
    assert end["status"] == "completed", end["message"]
    assert end["steps_completed"] > 0


def test_the_event_stream_sends_the_study_record_with_its_report(live_client: Any) -> None:
    run_id = live_client.post(f"{API}/live/run", json={"scenario": "consolidation"}).json()[
        "run_id"
    ]
    assert wait_for_end(live_client, run_id)["status"] == "completed"
    # The run is over, so the stream replays its queued events and ends at "done".
    with live_client.stream("GET", f"{API}/live/run/{run_id}/events") as response:
        body = "".join(response.iter_text())
    events = [block for block in body.split("\n\n") if block.startswith("event: ")]
    kinds = [block.split("\n", 1)[0].removeprefix("event: ") for block in events]
    assert kinds[-2:] == ["study", "done"]
    study = json.loads(events[-2].split("\ndata: ", 1)[1])
    sentences = [s["text"] for s in study["final_state"]["report"]["sentences"]]
    assert "Possible right consolidation." in sentences


def _report(client: Any, scenario: str) -> list[tuple[str, str]]:
    run_id = client.post(f"{API}/live/run", json={"scenario": scenario}).json()["run_id"]
    assert wait_for_end(client, run_id)["status"] == "completed"
    with client.stream("GET", f"{API}/live/run/{run_id}/events") as response:
        body = "".join(response.iter_text())
    study_event = next(b for b in body.split("\n\n") if b.startswith("event: study"))
    study = json.loads(study_event.split("\ndata: ", 1)[1])
    return [(s["kind"], s["text"]) for s in study["final_state"]["report"]["sentences"]]


def test_the_multiple_findings_scenario_writes_each_sentence_form(live_client: Any) -> None:
    # definite, probable and possible, with side and zone. The pneumothorax entry says the
    # upper zone, but the left-lung yes/no answer in the same sentence carries none, so the
    # sentence states no zone (decision 0010: the zone of its sided entries, if they agree).
    assert _report(live_client, "multiple") == [
        ("finding", "Possible left atelectasis in the lower zone."),
        ("finding", "There is left pneumothorax."),
        ("finding", "Probable left pleural effusion."),
        ("negative", "No cardiomegaly."),
        ("negative", "No enlarged cardiomediastinal silhouette."),
        ("negative", "No consolidation."),
        ("negative", "No fracture."),
    ]


@cache
def demo_run() -> ModuleType:
    path = REPO_ROOT / "scripts" / "demo_run.py"
    spec = importlib.util.spec_from_file_location("demo_run", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, module)
    spec.loader.exec_module(module)
    return module


def test_the_live_scenarios_are_the_demo_runs_scenarios() -> None:
    demo = demo_run()
    scripted = {s.name: s for s in [*demo.SCENARIOS, *demo.SHOWCASE_SCENARIOS]}
    assert sorted(s.name for s in SCENARIOS.values()) == sorted(scripted)
    for live_scenario in SCENARIOS.values():
        source = scripted[live_scenario.name]
        fields = ("reads", "zooms", "guidance", "controller", "probabilities")
        for name in fields:
            assert getattr(live_scenario, name) == getattr(source, name), (source.name, name)


def test_an_unknown_scenario_is_refused(live_client: Any) -> None:
    response = live_client.post(f"{API}/live/run", json={"scenario": "no-such-scenario"})
    assert response.status_code == 400


def test_a_scripted_run_pauses_after_each_step(tmp_path: Path) -> None:
    delay_s = 0.05
    client_iter = _live_client(tmp_path, step_delay_s=delay_s)
    client = next(client_iter)
    try:
        started = time.monotonic()
        run_id = client.post(f"{API}/live/run", json={"scenario": "normal"}).json()["run_id"]
        end = wait_for_end(client, run_id)
        elapsed = time.monotonic() - started
    finally:
        client_iter.close()
    assert end["status"] == "completed", end["message"]
    assert elapsed >= end["steps_completed"] * delay_s


def test_the_step_delay_defaults_to_a_followable_pace_and_is_never_negative() -> None:
    assert Settings().live_step_delay_s == DEFAULT_LIVE_STEP_DELAY_S >= 1.0
    with pytest.raises(ValueError):
        Settings(live_step_delay_s=-1)


class _FakeModelBackends:
    """Stands in for loaded model backends: scripted replies, and an images folder."""

    def __init__(self, images_dir: Path) -> None:
        from types import SimpleNamespace

        from chestxpg.models.images import ImageStore
        from chestxpg.vocab import load_vocabulary
        from chestxpg.webapi import live

        self.images = ImageStore.from_directory(images_dir)
        self.config = SimpleNamespace(vlm=SimpleNamespace(model_id="fake/vlm"))
        self._vocabulary = load_vocabulary(SPEC_VOCAB_PATH)
        self._live = live

    def executor_backends(self) -> Any:
        backends, _ = self._live._scripted_backends(SCENARIOS["normal"], self._vocabulary)
        return backends


@pytest.fixture
def model_client(tmp_path: Path) -> Iterator[Any]:
    images = tmp_path / "images"
    images.mkdir()
    (images / "b.png").write_bytes(b"not decoded: the replies are scripted (b)")
    (images / "a.jpg").write_bytes(b"not decoded: the replies are scripted (a)")
    for client in _live_client(tmp_path / "runs", step_delay_s=0.0):
        client.app.state.model_backends = _FakeModelBackends(images)
        yield client


def test_the_images_endpoint_lists_the_model_s_images_by_name(model_client: Any) -> None:
    images = model_client.get(f"{API}/live/images").json()
    assert sorted(i["name"] for i in images) == ["a.jpg", "b.png"]
    assert all(len(i["ref"]) == 64 for i in images)


def test_the_images_endpoint_lists_none_with_scripted_backends(live_client: Any) -> None:
    assert live_client.get(f"{API}/live/images").json() == []


def test_a_model_run_is_arm_d_as_on_test(model_client: Any, monkeypatch: Any) -> None:
    from chestxpg.executor.runners import QualityFlagUse
    from chestxpg.webapi import live

    configs: list[Any] = []
    real = live.standard_runners

    def recording(vocabulary: Any, config: Any) -> Any:
        configs.append(config)
        return real(vocabulary, config)

    monkeypatch.setattr(live, "standard_runners", recording)
    image = model_client.get(f"{API}/live/images").json()[1]
    response = model_client.post(f"{API}/live/run", json={"image_ref": image["ref"]})
    assert response.status_code == 200, response.text
    info = response.json()
    assert (info["backend_type"], info["graph_id"]) == ("model", live.FROZEN_GRAPH_ID)
    end = wait_for_end(model_client, info["run_id"])
    assert end["status"] == "completed", end["message"]
    (config,) = configs
    assert config.quality_flags is QualityFlagUse.ADVISORY
    assert config.other_placeholders  # the words of config/other_text.yaml


def test_a_model_run_refuses_an_image_the_server_does_not_have(model_client: Any) -> None:
    response = model_client.post(f"{API}/live/run", json={"image_ref": "0" * 64})
    assert response.status_code == 400
