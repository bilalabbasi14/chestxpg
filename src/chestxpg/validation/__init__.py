"""Graph invariants I1-I4 and structural checks B1-B9 (spec §3.4).

Also exports the draft relation vocabulary, optional node types, per-node worst-case call
costs, the B5 worst case (`worst_case_calls`), the reserve per node (`guaranteed_reserves`,
V7-13) and the input -> crop-side map (decision 0009),
the B8 text linter (`lint_text`, `lint_terms`, `lint_blockable_terms`), which the executor
reads too (decisions 0007, 0010), the template manifest loader (`load_template_ids`) for B7, the
arm template manifest loader (`load_arm_template_ids`, decision 0017), and the region schema ID
convention the template renderer reads covers from (decision 0017).
"""

from chestxpg.validation._budget import PLACEHOLDER_CAP_MESSAGE, guaranteed_reserves
from chestxpg.validation._budget import graph_worst_case_calls as worst_case_calls
from chestxpg.validation._budget import node_calls as worst_case_node_calls
from chestxpg.validation._lint import _blockable as lint_blockable_terms
from chestxpg.validation._lint import _terms as lint_terms
from chestxpg.validation._lint import lint_text
from chestxpg.validation._rules import (
    ASSESS_TEMPLATE_PREFIX,
    COVERS_SEPARATOR,
    CROP_NAMES,
    CROP_TEMPLATE_SUFFIX,
    INPUT_CROP_SIDES,
    NEXT,
    OPTION,
    OPTIONAL_TYPES,
    OUTPUT_SCHEMA_PREFIX,
    PROBE_K,
    RELATIONS,
    TRIGGERS,
    VARIANT_CODES,
    VERIFY_VARIANT,
)
from chestxpg.validation.freeze import GraphValidationError, validate_and_freeze
from chestxpg.validation.result import CheckFailure, CheckId, SkippedCheck, ValidationResult
from chestxpg.validation.templates import (
    DEFAULT_ARM_TEMPLATE_MANIFEST,
    DEFAULT_TEMPLATE_MANIFEST,
    ArmTemplateIds,
    TemplateManifestError,
    load_arm_template_ids,
    load_template_ids,
)
from chestxpg.validation.validator import validate, validate_file

__all__ = [
    "ASSESS_TEMPLATE_PREFIX",
    "COVERS_SEPARATOR",
    "CROP_NAMES",
    "CROP_TEMPLATE_SUFFIX",
    "DEFAULT_ARM_TEMPLATE_MANIFEST",
    "DEFAULT_TEMPLATE_MANIFEST",
    "INPUT_CROP_SIDES",
    "NEXT",
    "OPTION",
    "OPTIONAL_TYPES",
    "OUTPUT_SCHEMA_PREFIX",
    "PLACEHOLDER_CAP_MESSAGE",
    "PROBE_K",
    "RELATIONS",
    "TRIGGERS",
    "VARIANT_CODES",
    "VERIFY_VARIANT",
    "ArmTemplateIds",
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
    "load_arm_template_ids",
    "load_template_ids",
    "validate",
    "validate_and_freeze",
    "validate_file",
    "worst_case_calls",
    "worst_case_node_calls",
]
