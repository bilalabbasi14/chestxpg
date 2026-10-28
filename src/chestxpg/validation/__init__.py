"""Graph invariants I1-I4 and structural checks B1-B9 (spec §3.4).

Also exports the draft relation vocabulary, optional node types, per-node worst-case call
costs, the B5 worst case (`worst_case_calls`), the reserve per node (`guaranteed_reserves`,
V7-13) and the input -> crop-side map (decision 0009),
the B8 text linter (`lint_text`, `lint_terms`, `lint_blockable_terms`), which the executor
reads too (decisions 0007, 0010), and the template manifest loader (`load_template_ids`) for B7.
"""

from chestxpg.validation._budget import PLACEHOLDER_CAP_MESSAGE, guaranteed_reserves
from chestxpg.validation._budget import graph_worst_case_calls as worst_case_calls
from chestxpg.validation._budget import node_calls as worst_case_node_calls
from chestxpg.validation._lint import _blockable as lint_blockable_terms
from chestxpg.validation._lint import _terms as lint_terms
from chestxpg.validation._lint import lint_text
from chestxpg.validation._rules import (
    INPUT_CROP_SIDES,
    NEXT,
    OPTION,
    OPTIONAL_TYPES,
    RELATIONS,
    TRIGGERS,
)
from chestxpg.validation.freeze import GraphValidationError, validate_and_freeze
from chestxpg.validation.result import CheckFailure, CheckId, SkippedCheck, ValidationResult
from chestxpg.validation.templates import (
    DEFAULT_TEMPLATE_MANIFEST,
    TemplateManifestError,
    load_template_ids,
)
from chestxpg.validation.validator import validate, validate_file

__all__ = [
    "DEFAULT_TEMPLATE_MANIFEST",
    "INPUT_CROP_SIDES",
    "NEXT",
    "OPTION",
    "OPTIONAL_TYPES",
    "PLACEHOLDER_CAP_MESSAGE",
    "RELATIONS",
    "TRIGGERS",
    "CheckFailure",
    "CheckId",
    "GraphValidationError",
    "SkippedCheck",
    "TemplateManifestError",
    "ValidationResult",
    "guaranteed_reserves",
    "lint_blockable_terms",
    "lint_terms",
    "lint_text",
    "load_template_ids",
    "validate",
    "validate_and_freeze",
    "validate_file",
    "worst_case_calls",
    "worst_case_node_calls",
]
