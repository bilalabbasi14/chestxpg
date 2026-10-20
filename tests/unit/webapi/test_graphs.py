"""Meta and graph endpoints: registry index, graph with header, validation per check with
worst-case calls and reserve, structured diff (decisions 0008, 0009, 0012, 0013)."""

import importlib.metadata
import json
from typing import Any

import pytest

from chestxpg.graph.registry import GraphRegistry
from chestxpg.validation import CheckId
from chestxpg.viz import render_diff
from chestxpg.vocab import load_vocabulary
from tests.conftest import SPEC_VOCAB_PATH
from tests.unit.webapi.conftest import API, SEED_GRAPHS_DIR, get_json

PENDING = pytest.mark.xfail(strict=True, reason="graph endpoints land in a later commit")
ALL_CHECKS = [c.value for c in CheckId]


# ---------------------------------------------------------------------------
# meta
# ---------------------------------------------------------------------------


@PENDING
def test_meta_has_versions_vocabulary_hash_and_disclaimer(seed_client: Any) -> None:
    meta = get_json(seed_client, "/meta")

    assert meta["api_version"] == "v1"
    assert meta["app_version"] == importlib.metadata.version("chestxpg")
    assert meta["code_version"] == "test"
    assert meta["vocabulary_sha256"] == load_vocabulary(SPEC_VOCAB_PATH).sha256
    assert "Research use only" in meta["disclaimer"]
    assert "not a diagnostic device" in meta["disclaimer"]


@PENDING
def test_cors_allows_only_the_frontend_dev_origin(seed_client: Any) -> None:
    allowed = seed_client.get(API + "/meta", headers={"Origin": "http://localhost:5173"})
    other = seed_client.get(API + "/meta", headers={"Origin": "http://evil.example"})

    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in other.headers


# ---------------------------------------------------------------------------
# registry index and graph detail
# ---------------------------------------------------------------------------


@PENDING
def test_graph_list_is_the_registry_index(seed_client: Any) -> None:
    graphs = get_json(seed_client, "/graphs")["graphs"]
    index = json.loads((SEED_GRAPHS_DIR / "_index.json").read_text(encoding="utf-8"))

    assert graphs == index["graphs"]
    assert [g["graph_id"] for g in graphs] == ["seed-v0-draft"]
    assert graphs[0]["status"] == "draft"


@PENDING
def test_fixture_registry_lists_every_registered_graph(fixture_client: Any) -> None:
    ids = [g["graph_id"] for g in get_json(fixture_client, "/graphs")["graphs"]]

    assert ids == sorted(ids)
    assert set(ids) == {
        "backbone",
        "merged-lungs",
        "split-pleura",
        "b3-zoom-after-verify",
        "b5-cap-too-low",
        "b5-placeholder-cap",
    }


@PENDING
def test_seed_graph_detail_has_header_and_graph(seed_client: Any) -> None:
    detail = get_json(seed_client, "/graphs/seed-v0-draft")
    header, graph = detail["header"], detail["graph"]
    entry = GraphRegistry(SEED_GRAPHS_DIR).entry("seed-v0-draft")

    assert header["graph_id"] == "seed-v0-draft"
    assert header["sha256"] == entry.sha256
    assert header["status"] == "draft"
    assert header["parent_id"] is None
    assert header["vocabulary_sha256"] is None
    assert header["budget"]["max_calls"] == "<set from P0>"
    assert header["coverage_list"] == graph["coverage_list"]
    assert len(graph["nodes"]) == 30
    assert graph == json.loads((SEED_GRAPHS_DIR / "seed-v0-draft.json").read_text("utf-8"))


@PENDING
@pytest.mark.parametrize("graph_id", ["backbone", "merged-lungs", "split-pleura"])
def test_fixture_graph_detail(fixture_client: Any, graph_id: str) -> None:
    detail = get_json(fixture_client, f"/graphs/{graph_id}")

    assert detail["header"]["graph_id"] == detail["graph"]["graph_id"] == graph_id


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------


def _by_check(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    assert [c["check"] for c in report["checks"]] == ALL_CHECKS
    return {c["check"]: c for c in report["checks"]}


@PENDING
@pytest.mark.integrity
def test_seed_validation_fails_only_b5_for_the_placeholder_cap(seed_client: Any) -> None:
    report = get_json(seed_client, "/graphs/seed-v0-draft/validation")
    checks = _by_check(report)

    assert report["ok"] is False
    assert {k for k, c in checks.items() if c["status"] != "passed"} == {"B5"}
    (failure,) = checks["B5"]["failures"]
    assert checks["B5"]["status"] == "failed"
    assert failure["reason"] == "placeholder_cap"
    assert "placeholder" in failure["message"]
    assert report["call_cap"] == "<set from P0>"
    assert report["worst_case_calls"] == 33
    assert report["reserve_at_start"] == 19
    assert "bound" in report["note"]


@PENDING
def test_valid_fixture_passes_every_check(fixture_client: Any) -> None:
    report = get_json(fixture_client, "/graphs/backbone/validation")

    assert report["ok"] is True
    assert all(c["status"] == "passed" for c in _by_check(report).values())
    assert report["worst_case_calls"] == 22
    assert report["call_cap"] == 40


@PENDING
def test_failures_carry_messages_and_locations(fixture_client: Any) -> None:
    checks = _by_check(get_json(fixture_client, "/graphs/b3-zoom-after-verify/validation"))

    assert checks["B3"]["status"] == "failed"
    assert any(f["location"].startswith("node:") for f in checks["B3"]["failures"])
    assert all(f["message"] and f["reason"] is None for f in checks["B3"]["failures"])


@PENDING
def test_b5_reason_only_for_a_placeholder_cap(fixture_client: Any) -> None:
    low = _by_check(get_json(fixture_client, "/graphs/b5-cap-too-low/validation"))["B5"]
    placeholder = _by_check(get_json(fixture_client, "/graphs/b5-placeholder-cap/validation"))["B5"]

    assert [f["reason"] for f in low["failures"]] == [None]
    assert [f["reason"] for f in placeholder["failures"]] == ["placeholder_cap"]


# ---------------------------------------------------------------------------
# diff
# ---------------------------------------------------------------------------


def _summary_counts(markdown: str) -> dict[str, str]:
    lines = markdown.split("## Summary")[1].split("##")[0].strip().splitlines()
    return dict(line.removeprefix("- ").split(": ") for line in lines if line.startswith("- "))


@PENDING
def test_diff_of_a_graph_with_itself_is_empty(seed_client: Any) -> None:
    diff = get_json(seed_client, "/graphs/diff?old=seed-v0-draft&new=seed-v0-draft")

    assert diff["old_id"] == diff["new_id"] == "seed-v0-draft"
    for key in (
        "graph_fields",
        "nodes_added",
        "nodes_removed",
        "nodes_changed",
        "edges_added",
        "edges_removed",
        "edges_changed",
    ):
        assert diff[key] == [], key
    assert diff["node_order_changed"] is False


@PENDING
@pytest.mark.parametrize(
    ("old", "new"), [("backbone", "merged-lungs"), ("backbone", "split-pleura")]
)
def test_structured_diff_matches_the_markdown_diff(
    fixture_client: Any, fixture_dirs: Any, old: str, new: str
) -> None:
    """The API reuses the viz diff: its counts equal the Markdown summary's."""
    diff = get_json(fixture_client, f"/graphs/diff?old={old}&new={new}")
    registry = GraphRegistry(fixture_dirs[0])
    counts = _summary_counts(render_diff(registry.get(old), registry.get(new)))

    assert counts["nodes added"] == str(len(diff["nodes_added"]))
    assert counts["nodes removed"] == str(len(diff["nodes_removed"]))
    assert counts["nodes changed"] == str(len(diff["nodes_changed"]))
    assert counts["edges added"] == str(len(diff["edges_added"]))
    assert counts["edges removed"] == str(len(diff["edges_removed"]))
    assert counts["edges changed"] == str(len(diff["edges_changed"]))
    assert counts["graph fields changed"] == str(len(diff["graph_fields"]))
    assert counts["node order changed"] == ("yes" if diff["node_order_changed"] else "no")
    assert diff["nodes_added"] or diff["nodes_removed"] or diff["nodes_changed"]


@PENDING
def test_diff_names_changed_fields_with_raw_values(fixture_client: Any) -> None:
    diff = get_json(fixture_client, "/graphs/diff?old=backbone&new=merged-lungs")
    fields = {c["field"]: c for c in diff["graph_fields"]}

    assert fields["graph_id"]["old"] == "backbone"
    assert fields["graph_id"]["new"] == "merged-lungs"


@PENDING
def test_diff_needs_both_ids(seed_client: Any) -> None:
    assert seed_client.get(API + "/graphs/diff?old=seed-v0-draft").status_code == 422
