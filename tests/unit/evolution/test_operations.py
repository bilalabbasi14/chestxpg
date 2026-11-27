"""Operation sets: parsing, and applying them to a graph (spec v0.8 §7.3; decision 0024)."""

import json
from typing import Any

import pytest

from chestxpg.evolution import (
    OperationError,
    apply_operations,
    operation_set_schema,
    parse_operation_set,
)
from chestxpg.graph import Graph
from tests.conftest import FIXTURES_DIR

LOOP = FIXTURES_DIR / "graphs" / "valid" / "decide_zoom_record_loop.json"


def parent() -> Graph:
    return Graph.model_validate(json.loads(LOOP.read_text(encoding="utf-8")))


def op_set(*operations: dict[str, Any]) -> dict[str, Any]:
    return {"operations": list(operations), "rationale": "test"}


def edge(graph: Graph, source: str, target: str) -> Any:
    found = [e for e in graph.edges if (e.source, e.target) == (source, target)]
    assert len(found) == 1
    return found[0]


def node(graph: Graph, node_id: str) -> Any:
    found = [n for n in graph.nodes if n.id == node_id]
    assert len(found) == 1
    return found[0]


# -- parsing -------------------------------------------------------------------------------


def test_parses_every_operation_kind() -> None:
    parsed = parse_operation_set(
        op_set(
            {"op": "delete_edge", "source": "a", "target": "b", "relation": "NEXT"},
            {"op": "delete_node", "id": "a"},
            {"op": "add_node", "node": {"id": "z", "type": "ZOOM", "crop": "crop:left",
                                        "concept": "AIR_LEAK"}},
            {"op": "update_node", "id": "z", "fields": {"crop": "crop:right"}},
            {"op": "add_edge", "edge": {"source": "a", "target": "z", "relation": "OPTION"}},
            {"op": "update_edge", "source": "a", "target": "b", "relation": "NEXT",
             "fields": {"guidance": None}},
        )
    )  # fmt: skip
    assert [o.op for o in parsed.operations] == [
        "delete_edge", "delete_node", "add_node", "update_node", "add_edge", "update_edge",
    ]  # fmt: skip
    assert parsed.rationale == "test"


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"operations": []},  # no rationale
        {"operations": "x", "rationale": ""},
        op_set({"op": "rename_node", "id": "a"}),
        op_set({"op": "delete_node"}),
        op_set({"op": "delete_node", "id": "a", "extra": 1}),
        op_set({"op": "update_edge", "source": "a", "target": "b", "relation": "NEXT",
                "fields": {"relation": "OPTION"}}),
    ],
)  # fmt: skip
def test_rejects_malformed_sets(data: Any) -> None:
    with pytest.raises(OperationError) as raised:
        parse_operation_set(data)
    assert raised.value.code == "schema"


def test_empty_operation_list_is_valid() -> None:
    assert parse_operation_set(op_set()).operations == ()


def test_schema_is_json_schema_of_the_set() -> None:
    schema = operation_set_schema()
    assert schema["type"] == "object"
    assert set(schema["required"]) == {"operations", "rationale"}


# -- applying ------------------------------------------------------------------------------


def apply(*operations: dict[str, Any]) -> Graph:
    return apply_operations(parent(), parse_operation_set(op_set(*operations)), graph_id="cand")


def test_result_is_a_child_graph() -> None:
    child = apply()
    assert child.graph_id == "cand"
    assert child.parent_id == parent().graph_id
    assert child.nodes == parent().nodes and child.edges == parent().edges


def test_update_edge_text_and_clear_a_field() -> None:
    child = apply(
        {"op": "update_edge", "source": "decide_pleura", "target": "probe_pleura",
         "relation": "OPTION", "fields": {"guidance": "Use a repeated read.", "condition": None}},
    )  # fmt: skip
    changed = edge(child, "decide_pleura", "probe_pleura")
    assert changed.guidance == "Use a repeated read."
    assert changed.condition is None


def test_deletions_apply_before_additions() -> None:
    """An edge deleted and re-added in one set ends up with the new text (PG §C10.1)."""
    child = apply(
        {"op": "add_edge", "edge": {"source": "decide_pleura", "target": "probe_pleura",
                                    "relation": "OPTION", "guidance": "New text."}},
        {"op": "delete_edge", "source": "decide_pleura", "target": "probe_pleura",
         "relation": "OPTION"},
    )  # fmt: skip
    assert edge(child, "decide_pleura", "probe_pleura").guidance == "New text."


def test_delete_node_removes_its_edges() -> None:
    child = apply({"op": "delete_node", "id": "probe_pleura"})
    assert "probe_pleura" not in {n.id for n in child.nodes}
    assert all("probe_pleura" not in (e.source, e.target) for e in child.edges)


def test_add_zoom_with_its_edges() -> None:
    child = apply(
        {"op": "add_node", "node": {"id": "zoom_heart", "type": "ZOOM", "crop": "crop:left",
                                    "concept": "CARDIOMEGALY"}},
        {"op": "add_edge", "edge": {"source": "decide_heart", "target": "zoom_heart",
                                    "relation": "OPTION", "guidance": "Look again."}},
        {"op": "add_edge", "edge": {"source": "zoom_heart", "target": "decide_heart",
                                    "relation": "NEXT"}},
    )  # fmt: skip
    assert node(child, "zoom_heart").concept == "CARDIOMEGALY"
    assert edge(child, "decide_heart", "zoom_heart").relation == "OPTION"


def test_add_assess_region_derives_its_fixed_fields() -> None:
    """The template, schema, operation and call limit follow from covers and input (B7);
    the refiner never writes them."""
    child = apply(
        {"op": "delete_node", "id": "assess_pleura"},
        {"op": "add_node", "node": {"id": "assess_pleura_left", "type": "ASSESS_REGION",
                                    "covers": ["pleura"], "input": "crop:left"}},
    )  # fmt: skip
    added = node(child, "assess_pleura_left")
    kept = node(parent(), "assess_pleura")
    assert added.prompt_template == "assess_region:pleura:crop_left"
    assert added.output_schema == "region_findings_v2:pleura"
    assert added.operation == kept.operation
    assert added.max_calls == kept.max_calls


def test_update_assess_region_rederives_its_template() -> None:
    child = apply(
        {"op": "update_node", "id": "assess_lung_right",
         "fields": {"covers": ["lung_right", "lung_left"]}},
    )  # fmt: skip
    merged = node(child, "assess_lung_right")
    assert merged.prompt_template == "assess_region:lung_right+lung_left"
    assert merged.output_schema == "region_findings_v2:lung_right+lung_left"


def test_update_node_keeps_unnamed_fields() -> None:
    child = apply({"op": "update_node", "id": "zoom_pleura_left", "fields": {"crop": "crop:right"}})
    updated = node(child, "zoom_pleura_left")
    assert updated.crop == "crop:right"
    assert updated.concept == node(parent(), "zoom_pleura_left").concept


@pytest.mark.parametrize(
    ("operations", "code"),
    [
        ([{"op": "delete_node", "id": "nope"}], "unknown_node"),
        ([{"op": "update_node", "id": "nope", "fields": {}}], "unknown_node"),
        ([{"op": "delete_edge", "source": "start", "target": "end", "relation": "NEXT"}],
         "unknown_edge"),
        ([{"op": "update_edge", "source": "start", "target": "quality", "relation": "OPTION",
           "fields": {}}], "unknown_edge"),
        ([{"op": "add_node", "node": {"id": "verify", "type": "DECIDE"}}], "duplicate_node"),
        ([{"op": "add_edge", "edge": {"source": "start", "target": "quality",
                                      "relation": "NEXT"}}], "duplicate_edge"),
        ([{"op": "add_node", "node": {"id": "z", "type": "ZOOM"}}], "invalid_node"),
        ([{"op": "add_node", "node": {"id": "z", "type": "TELEPORT"}}], "invalid_node"),
        ([{"op": "update_node", "id": "zoom_pleura_left", "fields": {"k": 3}}], "invalid_node"),
        ([{"op": "add_edge", "edge": {"source": "start"}}], "invalid_edge"),
    ],
)  # fmt: skip
def test_application_errors(operations: list[dict[str, Any]], code: str) -> None:
    with pytest.raises(OperationError) as raised:
        apply(*operations)
    assert raised.value.code == code


def test_parent_is_unchanged() -> None:
    before = parent()
    apply_operations(
        before, parse_operation_set(op_set({"op": "delete_node", "id": "probe_pleura"})),
        graph_id="cand",
    )  # fmt: skip
    assert before == parent()


def test_a_set_restating_current_values_changes_nothing() -> None:
    from chestxpg.evolution import changes_nothing

    same = parent()
    loop_edge = edge(same, "decide_pleura", "probe_pleura")
    restated = apply(
        {"op": "update_edge", "source": "decide_pleura", "target": "probe_pleura",
         "relation": "OPTION", "fields": {"guidance": loop_edge.guidance}},
    )  # fmt: skip
    assert changes_nothing(same, restated)
    changed = apply({"op": "delete_node", "id": "probe_pleura"})
    assert not changes_nothing(same, changed)
