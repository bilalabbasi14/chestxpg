"""Graph rendering: a Markdown document with an embedded Mermaid diagram (spec §3.1-3.2, §7.4,
§14 M3: "graph visualisation").

`render(graph, "markdown")` gives the header (identity, hashes, budget, cycle policy,
coverage list), the Mermaid flowchart in graph node order, a node table with every field,
and the edge table that is the artefact of the C8 edge-text audit (§7.4): every edge's full
condition, guidance and pitfalls, never truncated. `render(graph, "mermaid")` gives the
diagram alone. Output is deterministic: the same graph gives byte-identical text.

Escaping is done in two places only: `mermaid_text` (labels: every character outside a small
safe set becomes a `#<code>;` entity) and `md_cell` (Markdown: HTML-escaped, newlines as
`<br>`). Mermaid node IDs are generated (`n0`, `n1`, ...; `m0` ... for edge endpoints that are
not nodes), so no graph ID ever reaches Mermaid syntax.
"""

import itertools
import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from chestxpg.graph.io import graph_sha256
from chestxpg.graph.models import Edge, Graph, Node, NodeType
from chestxpg.tracing.records import CallRecord, StudyRecord

Fmt = Literal["mermaid", "markdown"]

# Optional nodes (§3.2; E1) and the node kinds drawn with their own shape and class.
OPTIONAL_TYPES = frozenset({NodeType.ZOOM, NodeType.SECOND_READ, NodeType.PROBE})
TRIGGERS = "TRIGGERS"  # relation of a triggered check (decision 0009)
ENDPOINT_TYPES = frozenset({NodeType.START, NodeType.END})
# Node fields shown in the diagram label (all fields are in the node table).
LABEL_FIELDS = ("covers", "input", "variant", "crop", "concept", "concepts", "k")
EDGE_TABLE_TITLE = "Edges (C8 edge-text audit)"

_SAFE = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 _.,:=+/-")
_MD_ESCAPES = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    "|": "&#124;",
    "`": "&#96;",
    "*": "&#42;",
    "_": "&#95;",
    "[": "&#91;",
    "]": "&#93;",
    "\\": "&#92;",
    "~": "&#126;",
    "$": "&#36;",
}
# Shapes: (open, close) around the quoted label.
_SHAPES = {
    "startend": ('(["', '"])'),
    "decide": ('{"', '"}'),
    "optional": ('[/"', '"/]'),
    "mandatory": ('["', '"]'),
    "missing": ('["', '"]'),
}
CLASS_STYLES = {
    "startend": "fill:#e5e7eb,stroke:#374151",
    "mandatory": "fill:#dbeafe,stroke:#1e3a8a",
    "decide": "fill:#fef3c7,stroke:#92400e",
    "optional": "fill:#dcfce7,stroke:#166534,stroke-dasharray:4 3",
    "missing": "fill:#fee2e2,stroke:#991b1b,stroke-dasharray:2 2",
}
VISITED_NODE_STYLE = "stroke:#dc2626,stroke-width:3px"
VISITED_LINK_STYLE = "stroke:#dc2626,stroke-width:3px"


def mermaid_text(text: str) -> str:
    """Text safe inside a quoted Mermaid label: unsafe characters become `#<code>;`."""
    return "".join(c if c in _SAFE else f"#{ord(c)};" for c in text)


def md_cell(text: str) -> str:
    """Text safe in a Markdown table cell or list item: HTML-escaped, newlines as `<br>`."""
    escaped = "".join(_MD_ESCAPES.get(c, c) for c in text)
    return escaped.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")


def _value(value: object) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def node_kind(node: Node) -> str:
    if node.type in ENDPOINT_TYPES:
        return "startend"
    if node.type is NodeType.DECIDE:
        return "decide"
    if node.type in OPTIONAL_TYPES:
        return "optional"
    return "mandatory"


def node_fields(node: Node) -> dict[str, object]:
    """Every field of `node` except id and type, in model order."""
    data = node.model_dump(mode="json")
    return {k: v for k, v in data.items() if k not in ("id", "type")}


def _label_lines(node: Node) -> list[str]:
    fields = node_fields(node)
    lines = [node.id, node.type.value]
    for name in LABEL_FIELDS:
        if name in fields:
            value = fields[name]
            shown = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
            lines.append(f"{name}: {shown}")
    return lines


def _label(lines: Iterable[str]) -> str:
    return "<br/>".join(mermaid_text(line) for line in lines)


@dataclass
class Diagram:
    """A Mermaid flowchart under construction: node lines, edge lines, classes, link styles."""

    nodes: list[str] = field(default_factory=list)
    edges: list[str] = field(default_factory=list)
    classes: dict[str, list[str]] = field(default_factory=dict)
    styles: dict[str, str] = field(default_factory=dict)
    link_styles: list[tuple[list[int], str]] = field(default_factory=list)

    def node(self, mermaid_id: str, kind: str, lines: Iterable[str]) -> None:
        open_, close = _SHAPES[kind]
        self.nodes.append(f"    {mermaid_id}{open_}{_label(lines)}{close}")

    def edge(self, source: str, target: str, label: str, *, dotted: bool) -> int:
        arrow = "-.->" if dotted else "-->"
        self.edges.append(f'    {source} {arrow}|"{mermaid_text(label)}"| {target}')
        return len(self.edges) - 1

    def add_class(self, cls: str, mermaid_id: str, style: str) -> None:
        self.styles.setdefault(cls, style)
        self.classes.setdefault(cls, []).append(mermaid_id)

    def text(self) -> str:
        lines = ["flowchart TD", *self.nodes, *self.edges]
        lines += [f"    classDef {cls} {style}" for cls, style in self.styles.items()]
        lines += [f"    class {','.join(ids)} {cls}" for cls, ids in self.classes.items() if ids]
        lines += [
            f"    linkStyle {','.join(map(str, idx))} {style}"
            for idx, style in self.link_styles
            if idx
        ]
        return "\n".join(lines)


@dataclass
class Layout:
    """Mermaid IDs for graph nodes (`n<i>`, first occurrence of an ID wins) and for edge
    endpoints that are not nodes (`m<i>`), plus the problems found while laying out."""

    ids: dict[str, str]
    missing: dict[str, str]
    problems: list[str]

    @classmethod
    def of(cls, graph: Graph) -> "Layout":
        ids: dict[str, str] = {}
        problems: list[str] = []
        for index, node in enumerate(graph.nodes):
            if node.id in ids:
                problems.append(f"node ID {md_cell(node.id)} is used more than once")
            else:
                ids[node.id] = f"n{index}"
        missing: dict[str, str] = {}
        for number, edge in enumerate(graph.edges, start=1):
            for end, name in ((edge.source, "source"), (edge.target, "target")):
                if end not in ids:
                    if end not in missing:
                        missing[end] = f"m{len(missing)}"
                    problems.append(
                        f"edge E{number} {name} {md_cell(end)} is not a node of this graph"
                    )
        return cls(ids=ids, missing=missing, problems=problems)

    def id_of(self, node_id: str) -> str:
        return self.ids.get(node_id) or self.missing[node_id]


def edge_label(edge: Edge, number: int) -> str:
    """`RELATION E<n>`, with `: conditional` when the edge has a condition (text: edge table)."""
    return f"{edge.relation} E{number}" + (": conditional" if edge.condition else "")


def build_diagram(graph: Graph, layout: Layout) -> tuple[Diagram, list[int]]:
    """The flowchart of `graph`; returns it and the Mermaid link index of each graph edge."""
    diagram = Diagram()
    seen: set[str] = set()
    for node in graph.nodes:
        if node.id in seen:
            continue
        seen.add(node.id)
        kind = node_kind(node)
        mermaid_id = layout.ids[node.id]
        diagram.node(mermaid_id, kind, _label_lines(node))
        diagram.add_class(kind, mermaid_id, CLASS_STYLES[kind])
    for node_id, mermaid_id in layout.missing.items():
        diagram.node(mermaid_id, "missing", ["missing node", node_id])
        diagram.add_class("missing", mermaid_id, CLASS_STYLES["missing"])
    links = [
        diagram.edge(
            layout.id_of(e.source),
            layout.id_of(e.target),
            edge_label(e, number),
            dotted=e.condition is not None,
        )
        for number, e in enumerate(graph.edges, start=1)
    ]
    return diagram, links


def render(
    graph: Graph,
    fmt: Fmt = "mermaid",
    *,
    trace: StudyRecord | None = None,
    trace_calls: Sequence[CallRecord] = (),
) -> str:
    """`graph` as a Markdown document (`fmt="markdown"`) or a Mermaid diagram alone.

    With `trace` (one `StudyRecord`, e.g. from `tracing.load_run`), the visited nodes and
    edges are highlighted and the document gains a numbered step list; `trace_calls` (the
    run's call records) gives the calls per step. Path nodes that are not graph nodes, and
    transitions that are not graph edges, are reported under "Trace problems".
    """
    layout = Layout.of(graph)
    diagram, links = build_diagram(graph, layout)
    extra: list[str] = []
    if trace is not None:
        problems = overlay(diagram, graph, layout, links, trace)
        extra = _trace_sections(graph, trace, trace_calls, problems)
    if fmt == "mermaid":
        return diagram.text() + "\n"
    return document(graph, layout, diagram.text(), extra)


def overlay(
    diagram: Diagram, graph: Graph, layout: Layout, links: list[int], trace: StudyRecord
) -> list[str]:
    """Highlight the trace's nodes and edges in `diagram`; return the trace problems."""
    problems: list[str] = []
    path = trace.path
    for step in path:
        if step.node_id not in layout.ids:
            problems.append(
                f"step {step.step}: node {md_cell(step.node_id)} is not a node of this graph"
            )
    for node_id in dict.fromkeys(s.node_id for s in path):
        if node_id in layout.ids:
            diagram.add_class("visited", layout.ids[node_id], VISITED_NODE_STYLE)
    highlighted: list[int] = []
    for before, after in itertools.pairwise(path):
        index = _transition_edge(graph, before.node_id, after.node_id)
        if index is None:
            problems.append(
                f"steps {before.step} -> {after.step}: {md_cell(before.node_id)} -> "
                f"{md_cell(after.node_id)} is not an edge of this graph"
            )
        elif links[index] not in highlighted:
            highlighted.append(links[index])
    diagram.link_styles.append((sorted(highlighted), VISITED_LINK_STYLE))
    return problems


def _transition_edge(graph: Graph, before: str, after: str) -> int | None:
    """The index of the edge a path transition took, or None. A step from one triggered
    check to the next is the next side trip of the same ASSESS_REGION node: the executor
    runs every true TRIGGERS edge in order before its NEXT target (decisions 0007, 0009
    amendment), so that TRIGGERS edge is the one taken."""
    edges = graph.edges
    for i, e in enumerate(edges):
        if (e.source, e.target) == (before, after):
            return i
    for i, e in enumerate(edges):
        if (
            e.relation == TRIGGERS
            and e.target == after
            and any(
                t.relation == TRIGGERS and (t.source, t.target) == (e.source, before) for t in edges
            )
        ):
            return i
    return None


def _trace_sections(
    graph: Graph, trace: StudyRecord, calls: Sequence[CallRecord], problems: list[str]
) -> list[str]:
    per_step = Counter(
        (c.step, c.node_id)
        for c in calls
        if c.study_hash == trace.study_hash and c.run_id == trace.run_id
    )
    if trace.graph_id != graph.graph_id:
        problems = [
            f"the trace ran on graph {md_cell(trace.graph_id)}, not {md_cell(graph.graph_id)}",
            *problems,
        ]
    rows = [
        f"| {s.step} | {md_cell(s.node_id)} | {md_cell(s.action or '')} | {s.outcome.value} | "
        f"{per_step.get((s.step, s.node_id), 0)} |"
        for s in trace.path
    ]
    lines = [
        "## Trace",
        "",
        f"- study: {md_cell(trace.study_hash)}",
        f"- run: {md_cell(trace.run_id)}, arm {trace.arm.value}, split {trace.split.value}, "
        f"graph {md_cell(trace.graph_id)}",
        f"- steps: {len(trace.path)}, calls: {trace.totals.calls}",
        "",
        "| step | node | action | outcome | calls |",
        "|---|---|---|---|---|",
        *rows,
        "",
    ]
    if problems:
        lines += ["## Trace problems", "", *(f"- {p}" for p in problems), ""]
    return lines


def document(graph: Graph, layout: Layout, diagram: str, extra: Sequence[str] = ()) -> str:
    """The Markdown document: header, diagram, problems, `extra` sections, node and edge
    tables."""
    lines = [f"# Graph {md_cell(graph.graph_id)}", "", *_header(graph), "", "## Diagram", ""]
    lines += ["```mermaid", diagram, "```", ""]
    if layout.problems:
        lines += ["## Problems", "", *(f"- {p}" for p in layout.problems), ""]
    lines += list(extra)
    lines += _node_table(graph)
    lines += _edge_table(graph)
    return "\n".join(lines) + "\n"


def _header(graph: Graph) -> list[str]:
    budget = graph.budget
    policy = graph.cycle_policy
    return [
        f"- `graph_id`: {md_cell(graph.graph_id)}",
        f"- `parent_id`: {md_cell(graph.parent_id) if graph.parent_id is not None else 'none'}",
        f"- graph sha256: {graph_sha256(graph)}",
        f"- `schema_version`: {md_cell(graph.schema_version)}",
        f"- `vocabulary_version`: {md_cell(graph.vocabulary_version)}",
        f"- `vocabulary_sha256`: {graph.vocabulary_sha256 or 'not recorded'}",
        f"- budget: `max_calls` {md_cell(str(budget.max_calls))}, "
        f"`reserved_for_guaranteed` {md_cell(str(budget.reserved_for_guaranteed))}",
        f"- cycle policy: `allow_cycles` {str(policy.allow_cycles).lower()}, "
        f"`max_revisits_per_node` {policy.max_revisits_per_node}",
        f"- coverage list: {md_cell(', '.join(graph.coverage_list))}",
    ]


def fields_cell(fields: dict[str, object]) -> str:
    return "<br>".join(f"{md_cell(name)}: {md_cell(_value(v))}" for name, v in fields.items())


def _node_table(graph: Graph) -> list[str]:
    rows = [
        f"| {i} | {md_cell(n.id)} | {md_cell(n.type.value)} | {fields_cell(node_fields(n))} |"
        for i, n in enumerate(graph.nodes, start=1)
    ]
    return ["## Nodes", "", "| # | id | type | fields |", "|---|---|---|---|", *rows, ""]


def _edge_table(graph: Graph) -> list[str]:
    rows = [
        f"| E{i} | {md_cell(e.source)} | {md_cell(e.target)} | {md_cell(e.relation)} | "
        f"{md_cell(e.condition or '')} | {md_cell(e.guidance or '')} | "
        f"{md_cell(e.pitfalls or '')} |"
        for i, e in enumerate(graph.edges, start=1)
    ]
    return [
        f"## {EDGE_TABLE_TITLE}",
        "",
        "Every edge's full condition, guidance and pitfalls text, for the human review of edge "
        "text (spec §7.4, control C8). Nothing is truncated.",
        "",
        "| # | source | target | relation | condition | guidance | pitfalls |",
        "|---|---|---|---|---|---|---|",
        *rows,
        "",
    ]
