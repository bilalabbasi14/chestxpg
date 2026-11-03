"""Path safety (decision 0013; decision 0008 safe-ID rule): no request names a file. Graph IDs
must be safe and registered, run names must be an immediate child of the runs directory
holding a manifest, study hashes must be 64 lowercase hex. Everything else is 404."""

from typing import Any

import pytest

from chestxpg.data import TEST_HASH_KEY, study_hash
from tests.unit.webapi.conftest import API, DEMO_RUN

pytestmark = pytest.mark.integrity

UNKNOWN_HASH = study_hash("no such study", TEST_HASH_KEY)
DEMO_STUDY = study_hash("normal", TEST_HASH_KEY)

TRAVERSAL = [
    "..",
    "%2e%2e",
    "..%2F..%2Fdocs",
    "%2e%2e%2f%2e%2e%2fgraphs",
    "..%5C..%5Cgraphs",
    "%2Fetc%2Fpasswd",
    "C:%5CWindows",
    "C:",
    "~",
    ".hidden",
    "a%00b",
]
UNSAFE_GRAPH_IDS = [*TRAVERSAL, "_index", "Seed-v0-draft", "seed--v0", "con", "x" * 200]
BAD_RUNS = [*TRAVERSAL, "no-manifest", "stray.txt", "missing-run", "demo-20261020T000000Z.."]
# A literal ".." as the last segment is collapsed by the HTTP client before sending
# ("/studies/.." becomes the run URL itself), so it never reaches the server; the encoded
# spellings do and are rejected.
BAD_HASHES = [
    "abc",
    DEMO_STUDY.upper(),
    DEMO_STUDY[:63],
    DEMO_STUDY + "0",
    "g" * 64,
    *(t for t in TRAVERSAL if t != ".."),
    UNKNOWN_HASH,
]


def _served(client: Any, path: str) -> None:
    """Positive control: the valid spelling is served, so a 404 below is a rejection."""
    assert client.get(API + path).status_code == 200, path


def _rejected(client: Any, path: str) -> None:
    response = client.get(API + path)
    assert response.status_code == 404, (path, response.status_code, response.text)
    assert "root:" not in response.text and "[graphs]" not in response.text


@pytest.mark.parametrize("graph_id", [*UNSAFE_GRAPH_IDS, "no-such-graph"])
def test_unsafe_or_unknown_graph_ids_are_rejected(seed_client: Any, graph_id: str) -> None:
    _served(seed_client, "/graphs/seed-v0-draft/validation")
    _rejected(seed_client, f"/graphs/{graph_id}")
    _rejected(seed_client, f"/graphs/{graph_id}/validation")


@pytest.mark.parametrize("graph_id", [*UNSAFE_GRAPH_IDS, "no-such-graph"])
def test_unsafe_or_unknown_diff_ids_are_rejected(seed_client: Any, graph_id: str) -> None:
    _served(seed_client, "/graphs/diff?old=seed-v0-draft&new=seed-v0-draft")
    _rejected(seed_client, f"/graphs/diff?old={graph_id}&new=seed-v0-draft")
    _rejected(seed_client, f"/graphs/diff?old=seed-v0-draft&new={graph_id}")


@pytest.mark.parametrize("run", BAD_RUNS)
def test_bad_run_names_are_rejected(seed_client: Any, run: str) -> None:
    _served(seed_client, f"/runs/{DEMO_RUN}/studies/{DEMO_STUDY}/steps")
    _rejected(seed_client, f"/runs/{run}")
    _rejected(seed_client, f"/runs/{run}/studies")
    _rejected(seed_client, f"/runs/{run}/studies/{DEMO_STUDY}")
    _rejected(seed_client, f"/runs/{run}/studies/{DEMO_STUDY}/steps")


@pytest.mark.parametrize("study", BAD_HASHES)
def test_bad_or_unknown_study_hashes_are_rejected(seed_client: Any, study: str) -> None:
    _served(seed_client, f"/runs/{DEMO_RUN}/studies/{DEMO_STUDY}")
    _rejected(seed_client, f"/runs/{DEMO_RUN}/studies/{study}")
    _rejected(seed_client, f"/runs/{DEMO_RUN}/studies/{study}/steps")


def test_absolute_run_dir_outside_the_runs_dir_is_rejected(seed_client: Any, tmp_path: Any) -> None:
    """A real run directory elsewhere on disk is not reachable by any spelling."""
    _served(seed_client, f"/runs/{DEMO_RUN}")
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "manifest.json").write_bytes(b"{}")
    for spelling in (str(outside), outside.as_posix(), f"..%2F{outside.name}"):
        _rejected(seed_client, f"/runs/{spelling}")
