"""The executable library as the refiner sees it (spec v0.8 §7.3 table; decision 0024): what an
operation may use, read from the graph's template manifest, the vocabulary and the classifier
label table. Nothing here is a list of its own: the validator enforces the same values (B1,
B7, B9). The text describing each node type lives in the refiner's template set.
"""

from collections.abc import Set
from typing import Any

from chestxpg.evolution.guard import EDITABLE, FIXED_TYPES
from chestxpg.graph.models import NodeType
from chestxpg.validation import (
    ASSESS_TEMPLATE_PREFIX,
    COVERS_SEPARATOR,
    CROP_NAMES,
    CROP_TEMPLATE_SUFFIX,
    INPUT_CROP_SIDES,
    PROBE_K,
    RELATIONS,
    VARIANT_CODES,
    VERIFY_VARIANT,
)
from chestxpg.vocab.vocabulary import Vocabulary

ZOOM_PREFIX, PROBE_PREFIX = "zoom:", "probe:"
# a template ID suffix that is a retry form, not a node choice
_RETRY_SUFFIX = ":strict"


def _assess_options(template_ids: Set[str]) -> list[dict[str, Any]]:
    inputs = {side.value: name for name, side in INPUT_CROP_SIDES.items() if side is not None}
    full = next(name for name, side in INPUT_CROP_SIDES.items() if side is None)
    out = []
    for template in sorted(template_ids):
        if not template.startswith(ASSESS_TEMPLATE_PREFIX) or template.endswith(_RETRY_SUFFIX):
            continue
        rest = template.removeprefix(ASSESS_TEMPLATE_PREFIX)
        covers, _, side = rest.partition(CROP_TEMPLATE_SUFFIX)
        node_input = inputs.get(side, full) if side else full
        out.append({"covers": covers.split(COVERS_SEPARATOR), "input": node_input})
    return out


def _concepts(template_ids: Set[str], prefix: str, vocabulary: Vocabulary) -> list[str]:
    active = set(vocabulary.active_concept_ids())
    return sorted(
        t.removeprefix(prefix)
        for t in template_ids
        if t.startswith(prefix) and t.removeprefix(prefix) in active
    )


def executable_library(
    vocabulary: Vocabulary,
    template_ids: Set[str],
    classifier_concepts: Set[str],
) -> dict[str, Any]:
    """The library as JSON-ready data: per node type the values its fields may take, the
    fields an update may change, the relations, and the fixed node types."""
    verifier = sorted(c for c in VARIANT_CODES if VERIFY_VARIANT.fullmatch(c))
    return {
        "node_types": {
            NodeType.ASSESS_REGION.value: {"options": _assess_options(template_ids)},
            NodeType.ZOOM.value: {
                "concept": _concepts(template_ids, ZOOM_PREFIX, vocabulary),
                "crop": sorted(CROP_NAMES),
            },
            NodeType.PROBE.value: {
                "concept": _concepts(template_ids, PROBE_PREFIX, vocabulary),
                "k": sorted(PROBE_K),
            },
            NodeType.SECOND_READ.value: {"concepts": sorted(classifier_concepts)},
            NodeType.VERIFY_EVIDENCE.value: {"variant": verifier},
            NodeType.DECIDE.value: {},
            NodeType.RECORD.value: {},
            NodeType.QUALITY_CHECK.value: {},
        },
        "editable_fields": {t.value: sorted(f) for t, f in sorted(EDITABLE.items())},
        "fixed_node_types": sorted(t.value for t in FIXED_TYPES),
        "relations": sorted(RELATIONS),
        "edge_fields": ["condition", "guidance", "pitfalls"],
    }
