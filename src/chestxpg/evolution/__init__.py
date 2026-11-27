"""Graph self-evolution (spec v0.8 §7; decision 0024): operation sets and their applier, the
never-editable guard, the statistics aggregator and the refiner call.

Imports `graph`, `validation`, `vocab`, `state`, `tracing` and `backends`; nothing imports
`evolution` except scripts (decision 0002 amendment 2026-11-28).
"""

from chestxpg.evolution.guard import (
    EDITABLE,
    FIXED_TYPES,
    RESTRICTED,
    GuardFailure,
    Restriction,
    guard_graph,
    guard_operations,
    restriction_failures,
)
from chestxpg.evolution.operations import (
    AddEdge,
    AddNode,
    DeleteEdge,
    DeleteNode,
    EdgeFields,
    Operation,
    OperationError,
    OperationSet,
    UpdateEdge,
    UpdateNode,
    apply_operations,
    changes_nothing,
    operation_set_schema,
    parse_operation_set,
)

__all__ = [
    "EDITABLE",
    "FIXED_TYPES",
    "RESTRICTED",
    "AddEdge",
    "AddNode",
    "DeleteEdge",
    "DeleteNode",
    "EdgeFields",
    "GuardFailure",
    "Operation",
    "OperationError",
    "OperationSet",
    "Restriction",
    "UpdateEdge",
    "UpdateNode",
    "apply_operations",
    "changes_nothing",
    "guard_graph",
    "guard_operations",
    "operation_set_schema",
    "parse_operation_set",
    "restriction_failures",
]
