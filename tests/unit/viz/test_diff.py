"""Structural diff old -> new graph (spec §11.6 item 4: cumulative structural diff seed ->
evolved graph)."""

import importlib
import json
from typing import Any

import pytest

from chestxpg.graph import Graph
from tests.unit.viz.conftest import graph, mermaid_block, section

pytestmark = pytest.mark.xfail(strict=True, reason="diff is implemented in a later commit")


def _diff(old: Graph, new: Graph) -> str:
    text: str = importlib.import_module("chestxpg.viz").render_diff(old, new)
    return text


def _cell(text: str) -> str:
    from chestxpg.viz.render import md_cell

    return md_cell(text)


def test_identical_graphs_have_no_differences() -> None:
    md = _diff(graph("backbone"), graph("backbone"))

    assert "No structural differences." in md


def test_switched_variant_is_a_changed_node_field() -> None:
    md = _diff(graph("backbone"), graph("verifier_v2"))

    changed = section(md, "Nodes changed")
    assert _cell("verify") in changed
    assert _cell("variant") in changed
    assert _cell("V1_independent_support") in changed and _cell("V2_keep_full_read") in changed
    assert "nodes changed: 1" in section(md, "Summary")


def test_reordered_regions_change_the_edges_not_the_nodes() -> None:
    md = _diff(graph("backbone"), graph("reordered_regions"))

    summary = section(md, "Summary")
    assert "nodes added: 0" in summary and "nodes removed: 0" in summary
    added, removed = section(md, "Edges added"), section(md, "Edges removed")
    assert f"{_cell('quality')} | {_cell('assess_heart')}" in added
    assert f"{_cell('quality')} | {_cell('assess_lung_right')}" in removed


def test_merged_lungs_remove_nodes_and_change_covers() -> None:
    md = _diff(graph("backbone"), graph("merged_lungs"))

    removed = section(md, "Nodes removed")
    assert _cell("assess_lung_left") in removed and _cell("decide_lung_left") in removed
    changed = section(md, "Nodes changed")
    assert _cell("assess_lung_right") in changed and _cell("covers") in changed
    assert _cell('["lung_right", "lung_left"]') in changed


def test_added_loop_nodes_and_edges() -> None:
    md = _diff(graph("backbone"), graph("decide_zoom_record_loop"))

    added = section(md, "Nodes added")
    assert _cell("zoom_pleura_left") in added and _cell("record_pleura_left") in added
    edges = section(md, "Edges added")
    assert f"{_cell('decide_pleura')} | {_cell('zoom_pleura_left')}" in edges


def test_edge_text_change_is_a_changed_edge_field() -> None:
    data: dict[str, Any] = json.loads(graph("backbone").model_dump_json())
    data["edges"][3]["guidance"] = "Re-examine the right lung on the crop."
    md = _diff(graph("backbone"), Graph.model_validate(data))

    changed = section(md, "Edges changed")
    assert _cell("guidance") in changed
    assert _cell("Re-examine the right lung on the crop.") in changed


def test_graph_level_fields_are_compared() -> None:
    data: dict[str, Any] = json.loads(graph("backbone").model_dump_json())
    data["graph_id"], data["parent_id"] = "child", "backbone"
    data["budget"]["max_calls"] = 30
    md = _diff(graph("backbone"), Graph.model_validate(data))

    fields = section(md, "Graph fields changed")
    assert _cell("budget") in fields and "40" in fields and "30" in fields
    assert _cell("graph_id") in fields


def test_diff_diagram_colours_added_removed_and_changed() -> None:
    diagram = mermaid_block(_diff(graph("backbone"), graph("merged_lungs")))

    for cls in ["added", "removed", "changed"]:
        assert f"classDef {cls} " in diagram
    assert "class " in diagram


def test_diff_is_deterministic() -> None:
    old, new = graph("backbone"), graph("merged_lungs")

    assert _diff(old, new) == _diff(old, new)
