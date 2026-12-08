"""Live mode on scripted backends (decision 0013 amendment 2026-12-08): a run starts from the
request handler and the executor thread posts its events to the server's event loop. A
scripted run pauses after each step so the page can follow it (amendment 2026-12-09)."""

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from chestxpg.validation import DEFAULT_TEMPLATE_MANIFEST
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
