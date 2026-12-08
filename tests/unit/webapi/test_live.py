"""Live mode on scripted backends (decision 0013 amendment 2026-12-08): a run starts from the
request handler and the executor thread posts its events to the server's event loop."""

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from chestxpg.validation import DEFAULT_TEMPLATE_MANIFEST
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.unit.webapi.conftest import API, SEED_GRAPHS_DIR, _client

FINISHED = {"completed", "error", "cancelled"}


@pytest.fixture(scope="module")
def live_client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    runs: Path = tmp_path_factory.mktemp("live-runs")
    yield from _client(
        runs_dir=runs,
        graphs_dir=SEED_GRAPHS_DIR,
        vocabulary_path=SPEC_VOCAB_PATH,
        template_manifest_path=REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST,
        classifier_table_path=REPO_ROOT / "config" / "classifier_table.yaml",
        live_mode=True,
    )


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


def test_an_unknown_scenario_is_refused(live_client: Any) -> None:
    response = live_client.post(f"{API}/live/run", json={"scenario": "no-such-scenario"})
    assert response.status_code == 400
