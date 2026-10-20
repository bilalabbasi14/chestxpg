"""Read-only guarantee (decision 0013 W1): every route is GET, no route takes a file path,
and calling every endpoint leaves every file under the graph registry and the runs
directory byte-identical (no summary written, no registry index rewritten)."""

from pathlib import Path
from typing import Any

import pytest

from tests.unit.webapi.conftest import API, SEED_GRAPHS_DIR, file_hashes, get_json

pytestmark = pytest.mark.integrity


def _every_endpoint(client: Any) -> list[str]:
    """Every URL the API serves for this data set, discovered through the API itself."""
    urls = ["/meta", "/graphs"]
    graph_ids = [g["graph_id"] for g in get_json(client, "/graphs")["graphs"]]
    for graph_id in graph_ids:
        urls += [f"/graphs/{graph_id}", f"/graphs/{graph_id}/validation"]
    urls.append(f"/graphs/diff?old={graph_ids[0]}&new={graph_ids[-1]}")
    urls.append("/runs")
    for run in get_json(client, "/runs")["runs"]:
        name = run["run"]
        urls += [f"/runs/{name}", f"/runs/{name}/studies"]
        for study in get_json(client, f"/runs/{name}/studies")["studies"]:
            base = f"/runs/{name}/studies/{study['study_hash']}"
            urls += [base, f"{base}/steps"]
    return urls


def test_calling_every_endpoint_changes_no_file(seed_client: Any, seed_runs_dir: Path) -> None:
    before = file_hashes(SEED_GRAPHS_DIR, seed_runs_dir)
    urls = _every_endpoint(seed_client)
    for url in urls:
        get_json(seed_client, url)

    assert len(urls) > 15
    assert file_hashes(SEED_GRAPHS_DIR, seed_runs_dir) == before


def test_fixture_data_is_unchanged_too(
    fixture_client: Any, fixture_dirs: tuple[Path, Path]
) -> None:
    before = file_hashes(*fixture_dirs)
    for url in _every_endpoint(fixture_client):
        get_json(fixture_client, url)

    assert file_hashes(*fixture_dirs) == before


def test_routes_are_get_only_and_take_no_file_paths(seed_client: Any) -> None:
    """Checked on the app's own OpenAPI schema, the contract the frontend is built from."""
    paths = {p: ops for p, ops in seed_client.app.openapi()["paths"].items() if p.startswith(API)}

    assert len(paths) == 10
    for path, operations in paths.items():
        assert set(operations) == {"get"}, path
        parameters = operations["get"].get("parameters", [])
        assert {p["name"] for p in parameters if p["in"] == "path"} <= {
            "graph_id",
            "run",
            "study_hash",
        }, path
        assert {p["name"] for p in parameters if p["in"] == "query"} <= {"old", "new"}, path
        assert {p["in"] for p in parameters} <= {"path", "query"}, path


def test_write_methods_are_not_allowed(seed_client: Any) -> None:
    for method in ("post", "put", "patch", "delete"):
        response = getattr(seed_client, method)(API + "/graphs/seed-v0-draft")
        assert response.status_code == 405, method
