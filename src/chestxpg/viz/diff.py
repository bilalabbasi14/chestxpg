"""Structural diff old -> new graph (spec §11.6 item 4: "cumulative structural diff seed ->
F_r"), as Markdown with a Mermaid diagram colouring what changed.

Nodes are matched by ID and compared field by field (type included). Edges are matched by
(source, target), the n-th edge of a pair with the n-th; they are compared on relation,
condition, guidance and pitfalls. Graph-level fields (budget, coverage list, IDs, ...) are
compared too, and a change in node order is noted, since region order is evolvable (E4).
"""

from collections import Counter
from collections.abc import Iterable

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


def _changes(old: dict[str, object], new: dict[str, object]) -> list[tuple[str, str, str]]:
    """(field, old, new) for every field that differs; a missing field shows as empty."""
    out = []
    for name in dict.fromkeys([*old, *new]):
        before, after = old.get(name), new.get(name)
        if before != after:
            out.append(
                (
                    name,
                    "" if before is None else _value(before),
                    "" if after is None else _value(after),
                )
            )
    return out


def _graph_fields(graph: Graph) -> dict[str, object]:
    data = graph.model_dump(mode="json")
    return {k: v for k, v in data.items() if k not in ("nodes", "edges")}


def render_diff(old: Graph, new: Graph) -> str:
    """Markdown listing graph fields, nodes and edges added, removed and changed between
    `old` and `new`, with a Mermaid diagram of both graphs together."""
    old_nodes = {n.id: n for n in old.nodes}
    new_nodes = {n.id: n for n in new.nodes}
    added_nodes = [n for n in new.nodes if n.id not in old_nodes]
    removed_nodes = [n for n in old.nodes if n.id not in new_nodes]
    changed_nodes = {
        n.id: _changes(_node_record(old_nodes[n.id]), _node_record(n))
        for n in new.nodes
        if n.id in old_nodes and _node_record(old_nodes[n.id]) != _node_record(n)
    }
    common_old = [n.id for n in old.nodes if n.id in new_nodes]
    common_new = [n.id for n in new.nodes if n.id in old_nodes]
    order_changed = common_old != common_new

    old_edges, new_edges = _edge_keys(old.edges), _edge_keys(new.edges)
    added_edges = [k for k in new_edges if k not in old_edges]
    removed_edges = [k for k in old_edges if k not in new_edges]
    changed_edges = {
        k: changes
        for k in new_edges
        if k in old_edges
        and (
            changes := _changes(
                {f: getattr(old_edges[k], f) for f in EDGE_FIELDS},
                {f: getattr(new_edges[k], f) for f in EDGE_FIELDS},
            )
        )
    }
    graph_changes = _changes(_graph_fields(old), _graph_fields(new))

    lines = [
        f"# Graph diff: {md_cell(old.graph_id)} -> {md_cell(new.graph_id)}",
        "",
        "## Summary",
        "",
        f"- nodes added: {len(added_nodes)}",
        f"- nodes removed: {len(removed_nodes)}",
        f"- nodes changed: {len(changed_nodes)}",
        f"- node order changed: {'yes' if order_changed else 'no'}",
        f"- edges added: {len(added_edges)}",
        f"- edges removed: {len(removed_edges)}",
        f"- edges changed: {len(changed_edges)}",
        f"- graph fields changed: {len(graph_changes)}",
        "",
    ]
    if not (
        added_nodes
        or removed_nodes
        or changed_nodes
        or order_changed
        or added_edges
        or removed_edges
        or changed_edges
        or graph_changes
    ):
        lines += ["No structural differences.", ""]
    diagram = _diagram(
        new, removed_nodes, added_nodes, set(changed_nodes), old_edges, new_edges, changed_edges
    )
    lines += ["## Diagram", "", "```mermaid", diagram, "```", ""]
    lines += _table(
        "Graph fields changed",
        ["field", "old", "new"],
        [[name, before, after] for name, before, after in graph_changes],
    )
    lines += _table(
        "Nodes added",
        ["id", "type", "fields"],
        [[n.id, n.type.value, _fields_text(n)] for n in added_nodes],
    )
    lines += _table(
        "Nodes removed",
        ["id", "type", "fields"],
        [[n.id, n.type.value, _fields_text(n)] for n in removed_nodes],
    )
    lines += _table(
        "Nodes changed",
        ["id", "field", "old", "new"],
        [[node_id, *change] for node_id, changes in changed_nodes.items() for change in changes],
    )
    lines += _table(
        "Edges added",
        ["source", "target", *EDGE_FIELDS],
        [_edge_row(new_edges[k]) for k in added_edges],
    )
    lines += _table(
        "Edges removed",
        ["source", "target", *EDGE_FIELDS],
        [_edge_row(old_edges[k]) for k in removed_edges],
    )
    lines += _table(
        "Edges changed",
        ["source", "target", "field", "old", "new"],
        [[k[0], k[1], *change] for k, changes in changed_edges.items() for change in changes],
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
    changed_edges: dict[EdgeKey, list[tuple[str, str, str]]],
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
