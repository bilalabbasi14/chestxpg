"""Trace overlay from a run written by JsonlTracer for a 7b end-to-end study (spec §12.3,
§14 M3: graph visualisation + example traces)."""

import importlib
import itertools
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from chestxpg.state import PathStep
from chestxpg.tracing import CallRecord, StudyRecord
from tests.integration.test_pipeline_e2e import _graph, f, yn
from tests.integration.test_tracing_e2e import Traced
from tests.unit.viz.conftest import mermaid_block, section, table_rows

pytestmark = pytest.mark.xfail(strict=True, reason="trace overlay is implemented in a later commit")


def _render(record: StudyRecord, calls: Sequence[CallRecord] = (), fmt: str = "markdown") -> str:
    render = importlib.import_module("chestxpg.viz").render
    text: str = render(_graph(), fmt, trace=record, trace_calls=calls)
    return text


def _ids(diagram: str) -> dict[str, str]:
    """Graph node ID -> Mermaid ID, from the node lines."""
    out = {}
    for mermaid_id, label in re.findall(r'^    (n\d+)\S*?"([^"]*)"', diagram, re.M):
        node_id = re.sub(r"#(\d+);", lambda m: chr(int(m.group(1))), label).split("<br/>")[0]
        out[node_id] = mermaid_id
    return out


def _visited_class(diagram: str) -> set[str]:
    match = re.search(r"^    class ([\w,]+) visited$", diagram, re.M)
    return set(match.group(1).split(",")) if match else set()


def _highlighted_links(diagram: str) -> set[int]:
    match = re.search(r"^    linkStyle ([\d,]+) ", diagram, re.M)
    return {int(i) for i in match.group(1).split(",")} if match else set()


@pytest.fixture
def zoom_run(tmp_path: Path) -> Traced:
    return Traced(
        tmp_path / "zoom",
        lung_right={
            "findings": [f("lung_right", "AIR_LEAK", "indeterminate", side="right")],
            "yes_no": [yn("lung_right", "AIR_LEAK", "indeterminate")],
        },
        zoom=[{"assertion": "present_definite", "side": "right"}],
    )


def test_exactly_the_visited_nodes_and_edges_are_highlighted(zoom_run: Traced) -> None:
    (record,) = zoom_run.run.studies
    diagram = mermaid_block(_render(record, zoom_run.run.calls))
    ids = _ids(diagram)
    path = [s.node_id for s in record.path]

    assert _visited_class(diagram) == {ids[n] for n in set(path)}
    edges = _graph().edges
    expected = {
        i
        for i, e in enumerate(edges)
        for a, b in itertools.pairwise(path)
        if (e.source, e.target) == (a, b)
    }
    assert "zoom_lung_right" in path
    assert _highlighted_links(diagram) == expected
    assert len(expected) == len(path) - 1  # every transition is an edge of the graph


def test_numbered_step_list_with_calls(zoom_run: Traced) -> None:
    (record,) = zoom_run.run.studies
    md = _render(record, zoom_run.run.calls)
    rows = table_rows(section(md, "Trace"))[2:]

    assert len(rows) == len(record.path)
    calls_per_step: dict[int, int] = {}
    for call in zoom_run.run.calls:
        calls_per_step[call.step] = calls_per_step.get(call.step, 0) + 1
    for step, row in zip(record.path, rows, strict=True):
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert cells[0] == str(step.step)
        assert cells[3] == step.outcome.value
        assert cells[4] == str(calls_per_step.get(step.step, 0))
    assert sum(calls_per_step.values()) == record.totals.calls


def test_unknown_trace_nodes_and_transitions_are_reported(zoom_run: Traced) -> None:
    (record,) = zoom_run.run.studies
    ghost = PathStep(step=99, node_id="ghost_node", outcome=record.path[-1].outcome)
    tampered = record.model_copy(update={"path": [*record.path[:3], ghost, *record.path[3:]]})
    md = _render(tampered)

    problems = section(md, "Trace problems")
    assert "ghost&#95;node" in problems
    assert "not a node of this graph" in problems
    assert "not an edge of this graph" in problems  # the jumps around the ghost


def test_overlay_in_mermaid_format(zoom_run: Traced) -> None:
    (record,) = zoom_run.run.studies
    diagram = _render(record, fmt="mermaid")

    assert diagram.startswith("flowchart TD\n")
    assert "classDef visited " in diagram


def test_overlay_is_deterministic(zoom_run: Traced) -> None:
    (record,) = zoom_run.run.studies
    calls: Any = zoom_run.run.calls

    assert _render(record, calls) == _render(record, calls)
