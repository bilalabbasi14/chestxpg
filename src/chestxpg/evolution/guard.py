"""The never-editable guard (spec v0.8 §7.3, B2.18; decision 0024).

`guard_operations` refuses, before an operation set is applied, any operation that writes a
field the refiner may not edit or adds or deletes a node of a fixed type. `guard_graph`
compares the applied candidate with its parent on the graph-level fields that are never
editable and on every node of a fixed type. Template text, models, decoding, the vocabulary
and evaluator mappings live outside the graph, so no operation can reach them.

Editable node fields per type (§7.3 library; E6, E7, E9, E10, E12): ZOOM `crop`, `concept`;
PROBE `concept`, `k`; SECOND_READ `concepts`; VERIFY_EVIDENCE `variant`; ASSESS_REGION
`covers`, `input` (its template, schema, operation and `max_calls` are derived in code).
No other node type has an editable field. Edge fields: `condition`, `guidance`, `pitfalls`
(the operation model admits no other). Node `id` and `type` are never editable.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from chestxpg.evolution.operations import (
    ASSESS_DERIVED,
    AddNode,
    DeleteNode,
    OperationSet,
    UpdateNode,
)
from chestxpg.graph.models import Graph, NodeType

EDITABLE: dict[NodeType, frozenset[str]] = {
    NodeType.ZOOM: frozenset({"crop", "concept"}),
    NodeType.PROBE: frozenset({"concept", "k"}),
    NodeType.SECOND_READ: frozenset({"concepts"}),
    NodeType.VERIFY_EVIDENCE: frozenset({"variant"}),
    NodeType.ASSESS_REGION: frozenset({"covers", "input"}),
}
# one each, fixed by the design: the renderer's input and order, F1 only (W-1, W-2)
FIXED_TYPES = frozenset(
    {NodeType.START, NodeType.END, NodeType.GENERATE_REPORT, NodeType.FINAL_CHECK}
)
# graph-level fields no operation may change (§7.3 "Never editable")
FIXED_GRAPH_FIELDS = (
    "schema_version",
    "vocabulary_version",
    "vocabulary_sha256",
    "cycle_policy",
    "coverage_list",
    "budget",
)


@dataclass(frozen=True)
class GuardFailure:
    code: str  # not_editable, fixed_node, fixed_field
    message: str


def _type(value: object) -> NodeType | None:
    if not isinstance(value, str):
        return None
    try:
        return NodeType(value)
    except ValueError:
        return None


def guard_operations(parent: Graph, operations: OperationSet) -> list[GuardFailure]:
    """Operations that touch what is never editable. Unknown node IDs are left to the
    applier (`unknown_node`)."""
    types = {n.id: n.type for n in parent.nodes}
    out: list[GuardFailure] = []
    for op in operations.operations:
        if isinstance(op, DeleteNode) and types.get(op.id) in FIXED_TYPES:
            out.append(GuardFailure("fixed_node", f"{op.id}: a {types[op.id]} node is fixed"))
        elif isinstance(op, AddNode):
            node_type = _type(op.node.get("type"))
            if node_type in FIXED_TYPES:
                out.append(GuardFailure("fixed_node", f"a {node_type} node cannot be added"))
            elif node_type is NodeType.ASSESS_REGION:
                derived = sorted(set(op.node) & set(ASSESS_DERIVED))
                if derived:
                    out.append(GuardFailure("not_editable", f"set in code: {derived}"))
        elif isinstance(op, UpdateNode) and op.id in types:
            allowed = EDITABLE.get(types[op.id], frozenset())
            refused = sorted(set(op.fields) - allowed)
            if refused:
                out.append(
                    GuardFailure("not_editable", f"{op.id} ({types[op.id]}): fields {refused}")
                )
    return out


def guard_graph(parent: Graph, candidate: Graph) -> list[GuardFailure]:
    """Fixed graph-level fields and fixed-type nodes that differ from the parent."""
    out = [
        GuardFailure("fixed_field", name)
        for name in FIXED_GRAPH_FIELDS
        if getattr(parent, name) != getattr(candidate, name)
    ]
    fixed: Sequence[tuple[Graph, list[object]]] = [
        (g, [n for n in g.nodes if n.type in FIXED_TYPES]) for g in (parent, candidate)
    ]
    if fixed[0][1] != fixed[1][1]:
        out.append(GuardFailure("fixed_field", "nodes of fixed types"))
    assess = [
        {(n.operation, n.max_calls) for n in g.nodes if n.type is NodeType.ASSESS_REGION}
        for g in (parent, candidate)
    ]
    if assess[1] - assess[0]:
        out.append(GuardFailure("fixed_field", "ASSESS_REGION operation or max_calls"))
    return out
