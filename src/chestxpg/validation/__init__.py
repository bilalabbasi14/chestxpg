"""Graph invariants I1-I4 and structural checks B1-B9 (spec §3.4).

Also exports the draft relation vocabulary, optional node types and per-node worst-case
call costs (decision 0009), which the executor reads too (decision 0007).
"""

from chestxpg.validation._budget import node_calls as worst_case_node_calls
from chestxpg.validation._rules import NEXT, OPTION, OPTIONAL_TYPES, RELATIONS, TRIGGERS
from chestxpg.validation.freeze import GraphValidationError, validate_and_freeze
from chestxpg.validation.result import CheckFailure, CheckId, SkippedCheck, ValidationResult
from chestxpg.validation.validator import validate, validate_file

__all__ = [
    "NEXT",
    "OPTION",
    "OPTIONAL_TYPES",
    "RELATIONS",
    "TRIGGERS",
    "CheckFailure",
    "CheckId",
    "GraphValidationError",
    "SkippedCheck",
    "ValidationResult",
    "validate",
    "validate_and_freeze",
    "validate_file",
    "worst_case_node_calls",
]
