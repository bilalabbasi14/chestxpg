"""Operation sets, PG-style edits over the fixed executable library (spec v0.8 §7.3; decision
0024).

The refiner returns `{"operations": [...], "rationale": "..."}`. `parse_operation_set` checks
the shape only; `apply_operations` applies a set to a copy of the parent graph, deletions
first, then updates, then additions (PG §C10.1), each group in the order given. Whether the
result is allowed and well formed is for the never-editable guard and the validator.

Choices of decision 0024 (the spec leaves them open, §20 #45):
- `delete_edge` removes the one edge with that (source, target, relation);
- `delete_node` also removes the edges that touch the node;
- an ASSESS_REGION node's `prompt_template`, `output_schema`, `operation` and `max_calls`
  are derived in code: template and schema from `covers` and `input` (the B7 convention),
  operation and call limit copied from the parent's ASSESS_REGION nodes (never editable);
- `update_edge` sets only the named fields; `null` clears one.
"""

from collections.abc import Mapping
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from chestxpg.graph.models import Edge, Graph, Node, NodeType
from chestxpg.validation import (
    ASSESS_TEMPLATE_PREFIX,
    COVERS_SEPARATOR,
    CROP_TEMPLATE_SUFFIX,
    INPUT_CROP_SIDES,
    OUTPUT_SCHEMA_PREFIX,
)

# the fields of an ASSESS_REGION node that code derives (never written by the refiner)
ASSESS_DERIVED = ("prompt_template", "output_schema", "operation", "max_calls")


class OperationError(ValueError):
    """A set that cannot be parsed or applied; `code` is logged and shown to the refiner."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DeleteEdge(_Op):
    op: Literal["delete_edge"]
    source: str
    target: str
    relation: str


class DeleteNode(_Op):
    op: Literal["delete_node"]
    id: str


class AddNode(_Op):
    op: Literal["add_node"]
    node: dict[str, Any]


class UpdateNode(_Op):
    op: Literal["update_node"]
    id: str
    fields: dict[str, Any]


class AddEdge(_Op):
    op: Literal["add_edge"]
    edge: dict[str, Any]


class EdgeFields(_Op):
    """The edge fields an update may set (§7.3); a field left out is kept."""

    condition: str | None = None
    guidance: str | None = None
    pitfalls: str | None = None


class UpdateEdge(_Op):
    op: Literal["update_edge"]
    source: str
    target: str
    relation: str
    fields: EdgeFields


Operation = Annotated[
    DeleteEdge | DeleteNode | AddNode | UpdateNode | AddEdge | UpdateEdge,
    Field(discriminator="op"),
]


class OperationSet(_Op):
    operations: tuple[Operation, ...]
    rationale: str  # logged, never used by the gate (§7.3)


_SET = TypeAdapter(OperationSet)
_NODE: TypeAdapter[Node] = TypeAdapter(Node)


def parse_operation_set(data: Any) -> OperationSet:
    """The set in `data` (a parsed JSON reply). Raises `OperationError("schema")`."""
    try:
        return _SET.validate_python(data)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "reply"
        raise OperationError("schema", f"{where}: {first['msg']}") from None


def operation_set_schema() -> dict[str, Any]:
    """The JSON schema of an operation set, shown to the refiner."""
    return _SET.json_schema()


def _key(edge: Mapping[str, Any]) -> tuple[str, str, str]:
    return (edge["source"], edge["target"], edge["relation"])


def _assess_fixed(graph: Graph) -> dict[str, Any]:
    """`operation` and `max_calls` of the parent's ASSESS_REGION nodes (all the same)."""
    for node in graph.nodes:
        if node.type is NodeType.ASSESS_REGION:
            return {"operation": node.operation, "max_calls": node.max_calls}
    raise OperationError("invalid_node", "the parent graph has no ASSESS_REGION node")


def _derive(data: dict[str, Any], fixed: Mapping[str, Any]) -> dict[str, Any]:
    if data.get("type") != NodeType.ASSESS_REGION.value:
        return data
    covers = data.get("covers")
    if not isinstance(covers, list) or not all(isinstance(c, str) for c in covers):
        return data  # the node check reports it
    joined = COVERS_SEPARATOR.join(covers)
    side = INPUT_CROP_SIDES.get(data.get("input", ""))
    crop = "" if side is None else CROP_TEMPLATE_SUFFIX + side.value
    return {
        **data,
        **fixed,
        "prompt_template": ASSESS_TEMPLATE_PREFIX + joined + crop,
        "output_schema": OUTPUT_SCHEMA_PREFIX + joined,
    }


def _node(data: dict[str, Any]) -> dict[str, Any]:
    try:
        return _NODE.validate_python(data).model_dump(mode="json", exclude_none=True)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "node"
        message = f"{data.get('id', '?')}: {where}: {first['msg']}"
        raise OperationError("invalid_node", message) from None
    except (TypeError, AttributeError):
        raise OperationError("invalid_node", "a node must be a JSON object") from None


def apply_operations(graph: Graph, operations: OperationSet, *, graph_id: str) -> Graph:
    """The child of `graph` that `operations` give, with ID `graph_id`. Raises
    `OperationError` (`unknown_node`, `unknown_edge`, `duplicate_node`, `duplicate_edge`,
    `invalid_node`, `invalid_edge`)."""
    nodes = {n.id: n.model_dump(mode="json", exclude_none=True) for n in graph.nodes}
    edges = {_key(e := edge.model_dump(mode="json")): e for edge in graph.edges}
    fixed = _assess_fixed(graph)
    ops = operations.operations

    for op in ops:  # deletions
        if isinstance(op, DeleteEdge):
            if edges.pop((op.source, op.target, op.relation), None) is None:
                raise OperationError("unknown_edge", f"{op.source} -> {op.target} {op.relation}")
        elif isinstance(op, DeleteNode):
            if nodes.pop(op.id, None) is None:
                raise OperationError("unknown_node", op.id)
            edges = {k: e for k, e in edges.items() if op.id not in (k[0], k[1])}

    for op in ops:  # updates
        if isinstance(op, UpdateNode):
            if op.id not in nodes:
                raise OperationError("unknown_node", op.id)
            nodes[op.id] = _node(_derive({**nodes[op.id], **op.fields}, fixed))
        elif isinstance(op, UpdateEdge):
            key = (op.source, op.target, op.relation)
            if key not in edges:
                raise OperationError("unknown_edge", f"{op.source} -> {op.target} {op.relation}")
            edges[key] = {**edges[key], **op.fields.model_dump(include=op.fields.model_fields_set)}

    for op in ops:  # additions
        if isinstance(op, AddNode):
            node_id = op.node.get("id")
            if node_id in nodes:
                raise OperationError("duplicate_node", str(node_id))
            added = _node(_derive(dict(op.node), fixed))
            nodes[added["id"]] = added
        elif isinstance(op, AddEdge):
            try:
                new = Edge.model_validate(op.edge).model_dump(mode="json")
            except ValidationError as error:
                first = error.errors()[0]
                where = ".".join(str(p) for p in first["loc"]) or "edge"
                raise OperationError("invalid_edge", f"{where}: {first['msg']}") from None
            if _key(new) in edges:
                raise OperationError("duplicate_edge", " ".join(_key(new)))
            edges[_key(new)] = new

    data = graph.model_dump(mode="json", exclude_none=True)
    data |= {
        "graph_id": graph_id,
        "parent_id": graph.graph_id,
        "nodes": list(nodes.values()),
        "edges": list(edges.values()),
    }
    return Graph.model_validate(data)


def changes_nothing(parent: Graph, child: Graph) -> bool:
    """True when the child's nodes and edges equal the parent's (in any order): a set that
    restates current values, which the gate could only tie (§7.5 criterion 4)."""

    def key(graph: Graph) -> tuple[list[str], list[str]]:
        dump = [n.model_dump_json(exclude_none=True) for n in graph.nodes]
        edges = [e.model_dump_json() for e in graph.edges]
        return sorted(dump), sorted(edges)

    return key(parent) == key(child)
