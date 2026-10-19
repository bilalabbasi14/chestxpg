"""Question sets and per-node output schemas, generated from a validated vocabulary.

Spec §3.2 (template library), §4.1 (EvidenceEntry), §4.5 (assertion states, OTHER);
decisions D3, D12, D13; decision 0004 (merged regions, side crops, `absent` placement).
"""

from collections.abc import Sequence
from typing import Any

from chestxpg.enums import Assertion, ConceptStatus, Side, Zone
from chestxpg.vocab._checks import concept_sides
from chestxpg.vocab._file import FileConcept, FileVocabulary

JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"

# Side crops are named by patient side (spec §3.2 "Crop geometry and laterality").
CROP_SIDES = frozenset({Side.RIGHT, Side.LEFT})


def other_concept(vocab: FileVocabulary) -> FileConcept:
    """The single concept with status `other` (validation guarantees exactly one)."""
    (other,) = [c for c in vocab.concepts if c.status == ConceptStatus.OTHER]
    return other


def check_covers(vocab: FileVocabulary, covers: Sequence[str]) -> list[str]:
    """`covers` as a list: non-empty, distinct, every region known (`KeyError` otherwise)."""
    regions = list(covers)
    if not regions:
        raise ValueError("covers must list at least one region")
    if len(set(regions)) != len(regions):
        raise ValueError(f"covers lists a region more than once: {regions}")
    for region in regions:
        if region not in vocab.regions:
            raise KeyError(region)
    return regions


def finding_concepts(vocab: FileVocabulary, region: str) -> list[str]:
    """Structured findings list (D12): the region's `asks`, then OTHER."""
    return [*vocab.regions[region].asks, other_concept(vocab).id]


def yes_no_concepts(vocab: FileVocabulary, region: str) -> list[str]:
    """Explicit yes/no questions (D12): asked concepts with pertinent_negative.value true."""
    by_id = {c.id: c for c in vocab.concepts}
    return [
        concept_id
        for concept_id in vocab.regions[region].asks
        if (pn := by_id[concept_id].pertinent_negative) is not None and pn.value
    ]


def _union(lists: Sequence[Sequence[str]]) -> list[str]:
    return list(dict.fromkeys(item for items in lists for item in items))


def merged_concepts(vocab: FileVocabulary, covers: Sequence[str]) -> tuple[list[str], list[str]]:
    """Union of the covered regions' question sets: (findings list, yes/no), no duplicates.

    Order: by `covers`, then by each region's `asks`; OTHER last.
    """
    regions = check_covers(vocab, covers)
    other_id = other_concept(vocab).id
    asked = _union([vocab.regions[r].asks for r in regions])
    yes_no = _union([yes_no_concepts(vocab, r) for r in regions])
    return [*asked, other_id], yes_no


# DRAFT(spec§3.2): region_findings_v2 shape undefined; revisit when templates are written on PILOT
def region_output_schema(
    vocab: FileVocabulary, covers: Sequence[str], crop_side: Side | None
) -> dict[str, Any]:
    """JSON schema `region_findings_v2:<covers>`: {"findings": [...], "yes_no": [...]}.

    - findings: one branch per (covered region, asked concept) plus OTHER per region.
      `absent` is never a findings assertion; side = concept sides ∩ the region's
      `sides_allowed` (∩ {crop_side} for a side-crop variant).
    - yes_no: one branch per (covered region, asked pertinent-negative concept); the answer
      is one of the concept's assertions, so `absent` comes only from an explicit question.
      Answers need not be complete: an unanswered question yields no entry.
    """
    regions = check_covers(vocab, covers)
    if crop_side is not None:
        if crop_side not in CROP_SIDES:
            raise ValueError(f"crop side must be right or left (patient side), not {crop_side}")
        for region in regions:
            if crop_side.value not in vocab.regions[region].sides_allowed:
                raise ValueError(
                    f"crop side {crop_side.value!r} is not allowed in region {region} "
                    f"(sides_allowed {vocab.regions[region].sides_allowed})"
                )

    by_id = {c.id: c for c in vocab.concepts}
    other = other_concept(vocab)
    findings: list[dict[str, Any]] = []
    yes_no: list[dict[str, Any]] = []
    for region in regions:
        region_sides = _allowed_sides(vocab.regions[region].sides_allowed, crop_side)
        for concept_id in vocab.regions[region].asks:
            concept = by_id[concept_id]
            findings.append(_finding_branch(region, concept, region_sides))
        findings.append(_other_branch(region, other, region_sides))
        for concept_id in yes_no_concepts(vocab, region):
            yes_no.append(_yes_no_branch(region, by_id[concept_id]))

    return {
        "$schema": JSON_SCHEMA_DIALECT,
        "type": "object",
        "additionalProperties": False,
        "required": ["findings", "yes_no"],
        "properties": {"findings": _array_of(findings), "yes_no": _array_of(yes_no)},
    }


def _allowed_sides(sides_allowed: Sequence[str], crop_side: Side | None) -> list[str]:
    """Region sides in `Side` order, restricted to the crop's side if any."""
    allowed = set(sides_allowed)
    if crop_side is not None:
        allowed &= {crop_side.value}
    return [s.value for s in Side if s.value in allowed]


def _array_of(branches: list[dict[str, Any]]) -> dict[str, Any]:
    if not branches:
        return {"type": "array", "maxItems": 0}
    return {"type": "array", "items": {"anyOf": branches}}


def _object(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": required,
        "properties": properties,
    }


# DRAFT(vocab v0.2): n/a ("not specified") is added to side and zone in VLM output, beyond
# the per-concept lists, so the VLM never has to guess a location (GREEN category c; R7's
# "side never guessed"). Remove when vocab v0.2 adds n/a to the lists (0004 amendment).
def _with_unspecified(
    sides: list[str], zones: list[str], zone_applicable: bool
) -> tuple[list[str], list[str]]:
    """Add n/a to side when more than one side is left (not where the region or the crop
    already fixes it), and to zone wherever zone applies."""
    na = Side.NA.value
    if len(sides) > 1 and na not in sides:
        sides = [*sides, na]
    if zone_applicable and Zone.NA.value not in zones:
        zones = [*zones, Zone.NA.value]
    return sides, zones


def _finding_branch(region: str, concept: FileConcept, region_sides: list[str]) -> dict[str, Any]:
    assert concept.assertions is not None and concept.zone is not None  # validated
    concept_side_set = concept_sides(concept) or set()
    sides = [s for s in region_sides if s in concept_side_set]
    if not sides:
        raise ValueError(
            f"concept {concept.id} has no side left in region {region} "
            f"(concept sides {sorted(concept_side_set)}, allowed {region_sides})"
        )
    zones = concept.zone.values if concept.zone.applicable else [Zone.NA.value]
    sides, zones = _with_unspecified(sides, list(zones), concept.zone.applicable)
    assertions = [a for a in concept.assertions if a != Assertion.ABSENT.value]
    properties = {
        "region": {"const": region},
        "concept": {"const": concept.id},
        "assertion": {"enum": assertions},
        "side": {"enum": sides},
        "zone": {"enum": list(zones)},
        "severity": {"const": "n/a"},  # D13: no severity scale approved yet
    }
    return _object(properties, list(properties))


def _other_branch(region: str, other: FileConcept, region_sides: list[str]) -> dict[str, Any]:
    assert other.constraints is not None  # validated
    assertions = [a for a in other.constraints.assertions if a != Assertion.ABSENT.value]  # R2
    properties = {
        "region": {"const": region},
        "concept": {"const": other.id},
        "other_text": {"type": "string", "minLength": 1},  # token limit: runtime check
        "assertion": {"enum": assertions},
        "side": {"enum": region_sides},
    }
    required = ["region", "concept", "other_text", "assertion"]
    if not other.constraints.side_optional:
        required.append("side")
    return _object(properties, required)


def _yes_no_branch(region: str, concept: FileConcept) -> dict[str, Any]:
    assert concept.assertions is not None  # validated
    properties = {
        "region": {"const": region},
        "concept": {"const": concept.id},
        "answer": {"enum": list(concept.assertions)},
    }
    return _object(properties, list(properties))
