"""The never-editable guard (spec v0.8 §7.3, B2.18; decision 0024): an operation set touching a
fixed field is rejected before validation."""

import json
from typing import Any

import pytest

from chestxpg.evolution import apply_operations, guard_graph, guard_operations, parse_operation_set
from chestxpg.graph import Graph
from tests.conftest import FIXTURES_DIR

LOOP = FIXTURES_DIR / "graphs" / "valid" / "decide_zoom_record_loop.json"


def parent() -> Graph:
    return Graph.model_validate(json.loads(LOOP.read_text(encoding="utf-8")))


def codes(*operations: dict[str, Any]) -> list[str]:
    parsed = parse_operation_set({"operations": list(operations), "rationale": ""})
    return [f.code for f in guard_operations(parent(), parsed)]


def test_allowed_operations_pass() -> None:
    assert codes(
        {"op": "update_node", "id": "zoom_pleura_left", "fields": {"crop": "crop:right"}},
        {"op": "update_node", "id": "probe_pleura", "fields": {"k": 3}},
        {"op": "update_node", "id": "verify", "fields": {"variant": "V2"}},
        {"op": "update_node", "id": "assess_lung_right", "fields": {"input": "crop:right"}},
        {"op": "update_edge", "source": "decide_pleura", "target": "probe_pleura",
         "relation": "OPTION", "fields": {"pitfalls": "x"}},
        {"op": "delete_node", "id": "quality"},
        {"op": "add_node", "node": {"id": "zz", "type": "ZOOM", "crop": "crop:left",
                                    "concept": "AIR_LEAK"}},
        {"op": "add_node", "node": {"id": "a2", "type": "ASSESS_REGION", "covers": ["heart"],
                                    "input": "full_image"}},
    ) == []  # fmt: skip


@pytest.mark.parametrize(
    "operation",
    [
        {"op": "update_node", "id": "assess_heart", "fields": {"max_calls": 3}},
        {"op": "update_node", "id": "assess_heart", "fields": {"prompt_template": "x"}},
        {"op": "update_node", "id": "assess_heart", "fields": {"type": "DECIDE"}},
        {"op": "update_node", "id": "assess_heart", "fields": {"id": "other"}},
        {"op": "update_node", "id": "decide_heart", "fields": {"variant": "V1"}},
        {"op": "update_node", "id": "final", "fields": {"variant": "F1"}},
        {"op": "add_node", "node": {"id": "a2", "type": "ASSESS_REGION", "covers": ["heart"],
                                    "input": "full_image", "max_calls": 5}},
        {"op": "add_node", "node": {"id": "a2", "type": "ASSESS_REGION", "covers": ["heart"],
                                    "input": "full_image", "prompt_template": "x"}},
    ],
)  # fmt: skip
def test_fixed_fields_are_refused(operation: dict[str, Any]) -> None:
    assert codes(operation) == ["not_editable"]


@pytest.mark.parametrize(
    "operation",
    [
        {"op": "delete_node", "id": "start"},
        {"op": "delete_node", "id": "end"},
        {"op": "delete_node", "id": "generate"},
        {"op": "delete_node", "id": "final"},
        {"op": "add_node", "node": {"id": "g2", "type": "GENERATE_REPORT"}},
        {"op": "add_node", "node": {"id": "f2", "type": "FINAL_CHECK", "variant": "F1"}},
    ],
)
def test_fixed_node_types_cannot_be_added_or_deleted(operation: dict[str, Any]) -> None:
    assert codes(operation) == ["fixed_node"]


def test_unknown_ids_are_left_to_the_applier() -> None:
    assert codes({"op": "delete_node", "id": "nope"}) == []


@pytest.mark.parametrize(
    "change",
    [
        {"budget": {"max_calls": 99, "reserved_for_guaranteed": 8}},
        {"coverage_list": ["heart"]},
        {"cycle_policy": {"allow_cycles": False, "max_revisits_per_node": 0}},
        {"vocabulary_version": "other"},
        {"vocabulary_sha256": "0" * 64},
        {"schema_version": "1.1"},  # unchanged: allowed
    ],
)
def test_graph_level_fixed_fields(change: dict[str, Any]) -> None:
    data = json.loads(LOOP.read_text(encoding="utf-8")) | change
    candidate = Graph.model_validate(data)
    found = [f.code for f in guard_graph(parent(), candidate)]
    assert found == ([] if change == {"schema_version": "1.1"} else ["fixed_field"])


def test_applied_allowed_set_passes_the_graph_guard() -> None:
    parsed = parse_operation_set(
        {"operations": [{"op": "delete_node", "id": "probe_pleura"}], "rationale": ""}
    )
    child = apply_operations(parent(), parsed, graph_id="cand")
    assert guard_graph(parent(), child) == []


def test_the_v72_5_restriction() -> None:
    from chestxpg.evolution import RESTRICTED, restriction_failures

    def failures(*operations: dict[str, Any]) -> list[str]:
        parsed = parse_operation_set({"operations": list(operations), "rationale": ""})
        return [f.code for f in restriction_failures(parent(), parsed, RESTRICTED)]

    edge = {"op": "update_edge", "source": "decide_pleura", "target": "probe_pleura",
            "relation": "OPTION", "fields": {"pitfalls": "x"}}  # fmt: skip
    zoom = {"op": "add_node", "node": {"id": "zz", "type": "ZOOM", "crop": "crop:left",
                                       "concept": "AIR_LEAK"}}  # fmt: skip
    assert failures(edge, zoom, {"op": "delete_node", "id": "probe_pleura"}) == []
    assert failures(edge, edge, edge, edge) == ["too_many_operations"]
    assert failures({"op": "delete_node", "id": "quality"}) == ["operation_not_allowed"]
    assert failures({"op": "update_node", "id": "assess_heart", "fields": {"input": "x"}}) == [
        "operation_not_allowed"
    ]
    assert failures({"op": "add_edge", "edge": {"source": "decide_heart", "target": "zz",
                                                "relation": "OPTION"}}) == []  # fmt: skip
    assert failures({"op": "delete_edge", "source": "decide_pleura", "target": "probe_pleura",
                     "relation": "OPTION"}) == []  # fmt: skip
