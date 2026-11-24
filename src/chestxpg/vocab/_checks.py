"""Vocabulary validation (spec §4.5, §12.3 "Vocabulary tooling"; decision 0004).

`parse` checks a vocabulary mapping and raises one `VocabularyError` listing every problem.
Structure is checked first; the content checks run only on a well-formed file.
"""

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from chestxpg.enums import (
    Assertion,
    ConceptKind,
    ConceptQueryStatus,
    ConceptStatus,
    RegionStatus,
    Side,
    Zone,
)
from chestxpg.vocab._file import FileApplicable, FileConcept, FileLexicon, FileVocabulary
from chestxpg.vocab.errors import VocabularyError, VocabularyProblem

# Vocabulary `enums` keys mirrored by code enums (decision 0001).
MIRRORED_ENUMS: dict[str, type[StrEnum]] = {
    "side": Side,
    "zone": Zone,
    "assertion": Assertion,
    "region_status": RegionStatus,
    "concept_query_status": ConceptQueryStatus,
    "concept_status": ConceptStatus,
    "concept_kind": ConceptKind,
}

# Hard rules R1-R7 (vocab `hard_rules`, canonical numbering): each ID starts with "R<n>_".
# Rule identifiers are schema, like OTHER_CONCEPT_ID (decision 0004).
HARD_RULE_PREFIXES: tuple[str, ...] = tuple(f"R{n}_" for n in range(1, 8))

# The evaluator mapping whose labels the concepts' `chexpert_label` field names (spec §7.2).
LABEL_EVALUATOR = "chexbert"


def parse(data: Mapping[str, Any]) -> FileVocabulary:
    """Parse and validate a vocabulary mapping; raise `VocabularyError` on any problem."""
    if not isinstance(data, Mapping):
        raise VocabularyError([VocabularyProblem("yaml_invalid", "top level is not a mapping")])
    try:
        vocab = FileVocabulary.model_validate(dict(data))
    except ValidationError as e:
        raise VocabularyError(
            [
                VocabularyProblem(
                    "structure_invalid", f"{'.'.join(map(str, err['loc']))}: {err['msg']}"
                )
                for err in e.errors()
            ]
        ) from None

    labels = vocab.evaluator_mappings.get(LABEL_EVALUATOR)
    if (
        labels is None
        or labels.all_labels is None
        or labels.gate_labels is None
        or labels.inverse_map is None
    ):
        raise VocabularyError(
            [
                VocabularyProblem(
                    "structure_invalid",
                    f"evaluator_mappings.{LABEL_EVALUATOR} needs all_labels, gate_labels "
                    "and inverse_map",
                )
            ]
        )

    problems = [
        *_check_enums(vocab),
        *_check_hard_rules(vocab),
        *_check_concept_ids(vocab),
        *_check_values(vocab),
        *_check_active_concepts(vocab),
        *_check_regions(vocab),
        *_check_other(vocab),
        *_check_labels(vocab, labels.all_labels, labels.gate_labels, labels.inverse_map),
        *_check_lexicon(vocab),
    ]
    if problems:
        raise VocabularyError(problems)
    return vocab


def concept_sides(concept: FileConcept) -> set[str] | None:
    """Side values a concept can take; `{n/a}` if side is not applicable; None if undefined."""
    if concept.side is None:
        return None
    if not concept.side.applicable:
        return {Side.NA.value}
    return set(concept.side.values)


def _problem(code: str, message: str) -> VocabularyProblem:
    return VocabularyProblem(code, message)


def _check_enums(vocab: FileVocabulary) -> Iterable[VocabularyProblem]:
    for key, enum_cls in MIRRORED_ENUMS.items():
        expected = [m.value for m in enum_cls]
        actual = vocab.enums.get(key)
        if actual != expected:
            yield _problem(
                "enum_mismatch",
                f"enums.{key} is {actual} but chestxpg.enums.{enum_cls.__name__} is {expected}",
            )


def _check_hard_rules(vocab: FileVocabulary) -> Iterable[VocabularyProblem]:
    ids = [rule.id for rule in vocab.hard_rules]
    for prefix in HARD_RULE_PREFIXES:
        matching = [i for i in ids if i.startswith(prefix)]
        if not matching:
            yield _problem("hard_rules_missing", f"no hard rule with ID prefix {prefix}")
        elif len(matching) > 1:
            yield _problem("hard_rules_duplicate", f"several hard rules for {prefix}: {matching}")


def _check_concept_ids(vocab: FileVocabulary) -> Iterable[VocabularyProblem]:
    counts = Counter(c.id for c in vocab.concepts)
    for concept_id, n in counts.items():
        if n > 1:
            yield _problem("duplicate_concept_id", f"concept ID {concept_id} appears {n} times")


def _not_members(values: Iterable[str], enum_cls: type[StrEnum]) -> list[str]:
    allowed = {m.value for m in enum_cls}
    return [v for v in values if v not in allowed]


def _check_values(vocab: FileVocabulary) -> Iterable[VocabularyProblem]:
    for c in vocab.concepts:
        fields: list[tuple[str, Iterable[str], type[StrEnum]]] = [
            ("status", [c.status], ConceptStatus),
            ("kind", [c.kind], ConceptKind),
            ("assertions", c.assertions or [], Assertion),
            ("side", c.side.values if c.side else [], Side),
            ("zone", c.zone.values if c.zone else [], Zone),
            (
                "constraints.assertions",
                c.constraints.assertions if c.constraints else [],
                Assertion,
            ),
        ]
        for field, values, enum_cls in fields:
            for bad in _not_members(values, enum_cls):
                yield _problem(
                    "value_not_in_enum",
                    f"concept {c.id}: {field} value {bad!r} is not a {enum_cls.__name__}",
                )
    for region, spec in vocab.regions.items():
        for bad in _not_members(spec.sides_allowed, Side):
            yield _problem(
                "value_not_in_enum", f"region {region}: sides_allowed value {bad!r} is not a Side"
            )


def _missing_values(block: FileApplicable | None) -> bool:
    return block is None or (block.applicable and not block.values)


def _check_active_concepts(vocab: FileVocabulary) -> Iterable[VocabularyProblem]:
    for c in vocab.concepts:
        if c.status != ConceptStatus.ACTIVE:
            continue
        if c.owner_region not in vocab.regions:
            yield _problem(
                "owner_region_unknown",
                f"active concept {c.id}: owner_region {c.owner_region!r} is not a region",
            )
        for region in c.secondary_regions:
            if region not in vocab.regions:
                yield _problem(
                    "secondary_region_unknown",
                    f"active concept {c.id}: secondary region {region!r} is not a region",
                )
        if c.pertinent_negative is None:
            yield _problem(
                "pertinent_negative_missing", f"active concept {c.id} has no pertinent_negative"
            )
        if not c.assertions:
            yield _problem("active_field_missing", f"active concept {c.id} has no assertions")
        elif all(a == Assertion.ABSENT.value for a in c.assertions):
            # findings entries never take `absent` (decision 0004): nothing would be left
            yield _problem(
                "assertions_absent_only",
                f"active concept {c.id} has no assertion other than absent",
            )
        for name, block in [("side", c.side), ("zone", c.zone)]:
            if _missing_values(block):
                yield _problem(
                    "active_field_missing",
                    f"active concept {c.id}: {name} is missing or applicable without values",
                )


def _check_regions(vocab: FileVocabulary) -> Iterable[VocabularyProblem]:
    by_id = {c.id: c for c in vocab.concepts}
    for region, spec in vocab.regions.items():
        if not (spec.limitation_sentence or "").strip():
            yield _problem(
                "limitation_sentence_missing", f"region {region} has no limitation_sentence"
            )
        for concept_id, n in Counter(spec.asks).items():
            if n > 1:
                yield _problem("asks_duplicate", f"region {region} asks {concept_id} {n} times")
        for concept_id in dict.fromkeys(spec.asks):
            concept = by_id.get(concept_id)
            if concept is None or concept.status != ConceptStatus.ACTIVE:
                status = "unknown concept" if concept is None else f"status {concept.status}"
                yield _problem(
                    "asks_not_active",
                    f"region {region} asks {concept_id}, which is not an active concept ({status})",
                )
                continue
            sides = concept_sides(concept)
            if sides is not None and not sides & set(spec.sides_allowed):
                yield _problem(
                    "side_intersection_empty",
                    f"region {region} asks {concept_id}: concept sides {sorted(sides)} and "
                    f"sides_allowed {spec.sides_allowed} do not intersect",
                )


def _check_other(vocab: FileVocabulary) -> Iterable[VocabularyProblem]:
    others = [c for c in vocab.concepts if c.status == ConceptStatus.OTHER]
    if not others:
        yield _problem("other_missing", "no concept with status other")
        return
    if len(others) > 1:
        ids = [c.id for c in others]
        yield _problem("other_duplicate", f"several concepts with status other: {ids}")
        return
    (other,) = others
    if other.constraints is None:
        yield _problem("other_constraints_missing", f"{other.id} has no constraints.assertions")
    elif Assertion.ABSENT.value in other.constraints.assertions:
        yield _problem(
            "other_allows_absent", f"{other.id}: constraints.assertions includes absent (R2)"
        )


def _check_labels(
    vocab: FileVocabulary,
    all_labels_list: list[str],
    gate_labels: list[str],
    inverse_map: dict[str, list[str]],
) -> Iterable[VocabularyProblem]:
    where = f"evaluator_mappings.{LABEL_EVALUATOR}"
    all_labels = set(all_labels_list)

    for c in vocab.concepts:
        if c.chexpert_label is not None and c.chexpert_label not in all_labels:
            yield _problem(
                "chexpert_label_unknown",
                f"concept {c.id}: chexpert_label {c.chexpert_label!r} not in {where}.all_labels",
            )

    outside = [label for label in gate_labels if label not in all_labels]
    if outside:
        yield _problem(
            "gate_labels_not_subset", f"{where}.gate_labels not in all_labels: {outside}"
        )

    expected: dict[str, list[str]] = {}
    for c in vocab.concepts:
        if c.status == ConceptStatus.ACTIVE and c.chexpert_label is not None:
            expected.setdefault(c.chexpert_label, []).append(c.id)
    for label, concept_ids in inverse_map.items():
        if label not in all_labels:
            yield _problem(
                "inverse_map_inconsistent", f"{where}.inverse_map label {label!r} not in all_labels"
            )
        elif Counter(concept_ids) != Counter(expected.get(label, [])):
            yield _problem(
                "inverse_map_inconsistent",
                f"{where}.inverse_map[{label!r}] lists {concept_ids}; active concepts with "
                f"this label: {expected.get(label, [])}",
            )
    for label, concept_ids in expected.items():
        if label not in inverse_map:
            yield _problem(
                "inverse_map_inconsistent",
                f"{where}.inverse_map has no entry for {label!r} (active concepts {concept_ids})",
            )


# Placeholders each lexicon phrase may use (vocab `lexicon` comment; spec §4.5, D14).
ASSERTION_PLACEHOLDERS = frozenset({"side_adj", "display", "zone_phr"})
ZONE_PLACEHOLDERS = frozenset({"zone"})
DEVICE_PLACEHOLDERS = frozenset({"subtype_display", "side_adj"})
OTHER_PLACEHOLDERS = frozenset({"side_adj", "other_text"})


def _placeholders(phrase: str) -> set[str]:
    return set(re.findall(r"{([a-z_]+)}", phrase))


def _check_lexicon(vocab: FileVocabulary) -> Iterable[VocabularyProblem]:
    """A lexicon, when present, passes `lexicon_problems`."""
    if vocab.lexicon is not None:
        yield from lexicon_problems(vocab.lexicon)


def lexicon_problems(lexicon: FileLexicon) -> Iterable[VocabularyProblem]:
    """One phrase per assertion and only known placeholders; the zone and OTHER phrases
    contain {zone} and {other_text}. Also used for a lexicon file of its own."""
    expected = [a.value for a in Assertion]
    if sorted(lexicon.assertion_phrases) != sorted(expected):
        yield _problem(
            "lexicon_invalid",
            f"lexicon.assertion_phrases has {sorted(lexicon.assertion_phrases)}, needs {expected}",
        )
    phrases: list[tuple[str, str, frozenset[str], set[str]]] = [
        (f"assertion_phrases.{k}", v, ASSERTION_PLACEHOLDERS, set())
        for k, v in lexicon.assertion_phrases.items()
    ]
    phrases.append(("zone_phrase", lexicon.zone_phrase, ZONE_PLACEHOLDERS, {"zone"}))
    phrases.append(("other_present", lexicon.other_present, OTHER_PLACEHOLDERS, {"other_text"}))
    if lexicon.device_present is not None:
        phrases.append(("device_present", lexicon.device_present, DEVICE_PLACEHOLDERS, set()))
    if lexicon.absent_sided is not None:
        phrases.append(
            ("absent_sided.phrase", lexicon.absent_sided.phrase, ASSERTION_PLACEHOLDERS, set())
        )
    for name, phrase, allowed, required in phrases:
        found = _placeholders(phrase)
        if found - allowed or required - found:
            yield _problem(
                "lexicon_invalid",
                f"lexicon.{name} {phrase!r}: placeholders {sorted(found)}, allowed "
                f"{sorted(allowed)}, required {sorted(required)}",
            )
