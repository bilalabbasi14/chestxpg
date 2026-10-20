"""Structural diff old -> new graph (spec §11.6 item 4: "cumulative structural diff seed ->
F_r"): `graph_diff` as data (the reviewer API serves it, decision 0013) and `render_diff` as
Markdown with a Mermaid diagram colouring what changed.

Nodes are matched by ID and compared field by field (type included). Edges are matched by
(source, target), the n-th edge of a pair with the n-th; they are compared on relation,
condition, guidance and pitfalls. Graph-level fields (budget, coverage list, IDs, ...) are
compared too, and a change in node order is noted, since region order is evolvable (E4).
"""

from collections import Counter
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict

from chestxpg.graph.models import Edge, Graph, Node
from chestxpg.viz.render import (
    CLASS_STYLES,
    Diagram,
    _label_lines,
    _value,
    edge_label,
    md_cell,
    node_fields,
    node_kind,
)

STATUS_STYLES = {
    "added": "fill:#bbf7d0,stroke:#15803d,stroke-width:2px",
    "removed": "fill:#fecaca,stroke:#b91c1c,stroke-dasharray:4 3",
    "changed": "fill:#fde68a,stroke:#b45309,stroke-width:2px",
}
LINK_STYLES = {
    "added": "stroke:#15803d,stroke-width:3px",
    "removed": "stroke:#b91c1c,stroke-width:2px,stroke-dasharray:4 3",
    "changed": "stroke:#b45309,stroke-width:3px",
}
EDGE_FIELDS = ("relation", "condition", "guidance", "pitfalls")

EdgeKey = tuple[str, str, int]  # (source, target, n-th edge of that pair)


class _DiffModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FieldChange(_DiffModel):
    """One field that differs, with its JSON values; a field missing on one side is None."""

    field: str
    old: Any = None
    new: Any = None


class NodeChange(_DiffModel):
    node_id: str
    changes: list[FieldChange]


class EdgeEntry(_DiffModel):
    """An edge with its match key: the `index`-th edge from `source` to `target`."""

    source: str
    target: str
    index: int
    edge: Edge


class EdgeChange(_DiffModel):
    source: str
    target: str
    index: int
    changes: list[FieldChange]


class GraphDiff(_DiffModel):
    """What `render_diff` renders, as data."""

    old_id: str
    new_id: str
    graph_fields: list[FieldChange]
    nodes_added: list[Node]
    nodes_removed: list[Node]
    nodes_changed: list[NodeChange]
    node_order_changed: bool
    edges_added: list[EdgeEntry]
    edges_removed: list[EdgeEntry]
    edges_changed: list[EdgeChange]

    def is_empty(self) -> bool:
        return not (
            self.graph_fields
            or self.nodes_added
            or self.nodes_removed
            or self.nodes_changed
            or self.node_order_changed
            or self.edges_added
            or self.edges_removed
            or self.edges_changed
        )


def _edge_keys(edges: Iterable[Edge]) -> dict[EdgeKey, Edge]:
    seen: Counter[tuple[str, str]] = Counter()
    keyed: dict[EdgeKey, Edge] = {}
    for edge in edges:
        pair = (edge.source, edge.target)
        keyed[(*pair, seen[pair])] = edge
        seen[pair] += 1
    return keyed


def _node_record(node: Node) -> dict[str, object]:
    return {"type": node.type.value, **node_fields(node)}


def _changes(old: dict[str, object], new: dict[str, object]) -> list[FieldChange]:
    """Every field that differs, in first-seen order."""
    return [
        FieldChange(field=name, old=old.get(name), new=new.get(name))
        for name in dict.fromkeys([*old, *new])
        if old.get(name) != new.get(name)
    ]


def _graph_fields(graph: Graph) -> dict[str, object]:
    data = graph.model_dump(mode="json")
    return {k: v for k, v in data.items() if k not in ("nodes", "edges")}


def _entry(key: EdgeKey, edge: Edge) -> EdgeEntry:
    return EdgeEntry(source=key[0], target=key[1], index=key[2], edge=edge)


def graph_diff(old: Graph, new: Graph) -> GraphDiff:
    """Graph fields, nodes and edges added, removed and changed between `old` and `new`,
    and whether the order of the nodes both graphs have changed."""
    old_nodes = {n.id: n for n in old.nodes}
    new_nodes = {n.id: n for n in new.nodes}
    common_old = [n.id for n in old.nodes if n.id in new_nodes]
    common_new = [n.id for n in new.nodes if n.id in old_nodes]
    old_edges, new_edges = _edge_keys(old.edges), _edge_keys(new.edges)
    edges_changed = []
    for key, edge in new_edges.items():
        if key not in old_edges:
            continue
        changes = _changes(
            {f: getattr(old_edges[key], f) for f in EDGE_FIELDS},
            {f: getattr(edge, f) for f in EDGE_FIELDS},
        )
        if changes:
            edges_changed.append(
                EdgeChange(source=key[0], target=key[1], index=key[2], changes=changes)
            )
    return GraphDiff(
        old_id=old.graph_id,
        new_id=new.graph_id,
        graph_fields=_changes(_graph_fields(old), _graph_fields(new)),
        nodes_added=[n for n in new.nodes if n.id not in old_nodes],
        nodes_removed=[n for n in old.nodes if n.id not in new_nodes],
        nodes_changed=[
            NodeChange(
                node_id=n.id, changes=_changes(_node_record(old_nodes[n.id]), _node_record(n))
            )
            for n in new.nodes
            if n.id in old_nodes and _node_record(old_nodes[n.id]) != _node_record(n)
        ],
        node_order_changed=common_old != common_new,
        edges_added=[_entry(k, e) for k, e in new_edges.items() if k not in old_edges],
        edges_removed=[_entry(k, e) for k, e in old_edges.items() if k not in new_edges],
        edges_changed=edges_changed,
    )


def _shown(value: object) -> str:
    return "" if value is None else _value(value)


def _change_cells(change: FieldChange) -> list[str]:
    return [change.field, _shown(change.old), _shown(change.new)]


def render_diff(old: Graph, new: Graph) -> str:
    """Markdown listing graph fields, nodes and edges added, removed and changed between
    `old` and `new` (`graph_diff`), with a Mermaid diagram of both graphs together."""
    diff = graph_diff(old, new)
    lines = [
        f"# Graph diff: {md_cell(old.graph_id)} -> {md_cell(new.graph_id)}",
        "",
        "## Summary",
        "",
        f"- nodes added: {len(diff.nodes_added)}",
        f"- nodes removed: {len(diff.nodes_removed)}",
        f"- nodes changed: {len(diff.nodes_changed)}",
        f"- node order changed: {'yes' if diff.node_order_changed else 'no'}",
        f"- edges added: {len(diff.edges_added)}",
        f"- edges removed: {len(diff.edges_removed)}",
        f"- edges changed: {len(diff.edges_changed)}",
        f"- graph fields changed: {len(diff.graph_fields)}",
        "",
    ]
    if diff.is_empty():
        lines += ["No structural differences.", ""]
    diagram = _diagram(
        new,
        diff.nodes_removed,
        diff.nodes_added,
        {c.node_id for c in diff.nodes_changed},
        _edge_keys(old.edges),
        _edge_keys(new.edges),
        {(c.source, c.target, c.index) for c in diff.edges_changed},
    )
    lines += ["## Diagram", "", "```mermaid", diagram, "```", ""]
    lines += _table(
        "Graph fields changed",
        ["field", "old", "new"],
        [_change_cells(c) for c in diff.graph_fields],
    )
    lines += _table(
        "Nodes added",
        ["id", "type", "fields"],
        [[n.id, n.type.value, _fields_text(n)] for n in diff.nodes_added],
    )
    lines += _table(
        "Nodes removed",
        ["id", "type", "fields"],
        [[n.id, n.type.value, _fields_text(n)] for n in diff.nodes_removed],
    )
    lines += _table(
        "Nodes changed",
        ["id", "field", "old", "new"],
        [[c.node_id, *_change_cells(x)] for c in diff.nodes_changed for x in c.changes],
    )
    lines += _table(
        "Edges added",
        ["source", "target", *EDGE_FIELDS],
        [_edge_row(e.edge) for e in diff.edges_added],
    )
    lines += _table(
        "Edges removed",
        ["source", "target", *EDGE_FIELDS],
        [_edge_row(e.edge) for e in diff.edges_removed],
    )
    lines += _table(
        "Edges changed",
        ["source", "target", "field", "old", "new"],
        [[c.source, c.target, *_change_cells(x)] for c in diff.edges_changed for x in c.changes],
    )
    return "\n".join(lines) + "\n"


def _fields_text(node: Node) -> str:
    return "\n".join(f"{name}: {_value(v)}" for name, v in node_fields(node).items())


def _edge_row(edge: Edge) -> list[str]:
    return [edge.source, edge.target, *(getattr(edge, f) or "" for f in EDGE_FIELDS)]


def _table(title: str, header: list[str], rows: list[list[str]]) -> list[str]:
    lines = [f"## {title}", ""]
    if not rows:
        return [*lines, "None.", ""]
    lines += ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(md_cell(cell) for cell in row) + " |" for row in rows]
    return [*lines, ""]


def _diagram(
    new: Graph,
    removed_nodes: list[Node],
    added_nodes: list[Node],
    changed: set[str],
    old_edges: dict[EdgeKey, Edge],
    new_edges: dict[EdgeKey, Edge],
    changed_edges: set[EdgeKey],
) -> str:
    """Both graphs in one flowchart: the new graph's nodes, then the removed ones."""
    diagram = Diagram()
    ids: dict[str, str] = {}
    added = {n.id for n in added_nodes}
    for index, node in enumerate([*new.nodes, *removed_nodes]):
        if node.id in ids:
            continue
        mermaid_id = f"n{index}"
        ids[node.id] = mermaid_id
        kind = node_kind(node)
        diagram.node(mermaid_id, kind, _label_lines(node))
        diagram.add_class(kind, mermaid_id, CLASS_STYLES[kind])
    for node in removed_nodes:
        diagram.add_class("removed", ids[node.id], STATUS_STYLES["removed"])
    for node_id in [n.id for n in new.nodes if n.id in added]:
        diagram.add_class("added", ids[node_id], STATUS_STYLES["added"])
    for node_id in [n.id for n in new.nodes if n.id in changed]:
        diagram.add_class("changed", ids[node_id], STATUS_STYLES["changed"])
    for status, style in STATUS_STYLES.items():
        diagram.styles.setdefault(status, style)

    def endpoint(node_id: str) -> str:
        if node_id not in ids:
            ids[node_id] = f"m{sum(v.startswith('m') for v in ids.values())}"
            diagram.node(ids[node_id], "missing", ["missing node", node_id])
            diagram.add_class("missing", ids[node_id], CLASS_STYLES["missing"])
        return ids[node_id]

    links: dict[str, list[int]] = {"added": [], "removed": [], "changed": []}
    for number, (key, edge) in enumerate(new_edges.items(), start=1):
        index = diagram.edge(
            endpoint(edge.source),
            endpoint(edge.target),
            edge_label(edge, number),
            dotted=edge.condition is not None,
        )
        if key not in old_edges:
            links["added"].append(index)
        elif key in changed_edges:
            links["changed"].append(index)
    for key, edge in old_edges.items():
        if key not in new_edges:
            index = diagram.edge(
                endpoint(edge.source),
                endpoint(edge.target),
                f"removed {edge.relation}",
                dotted=True,
            )
            links["removed"].append(index)
    for status, indices in links.items():
        diagram.link_styles.append((indices, LINK_STYLES[status]))
    return diagram.text()
