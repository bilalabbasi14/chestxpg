"""The labeler's values and tables (spec v0.7 §7.5, §7.2, §8.3; D5-D8, D11; decision 0015).

Every table is read from the vocabulary's `evaluator_mappings.chexbert` block (hard rule 1):
the labeler's labels, the gate labels, the assertion rules, the label families, the inverse
map and the strata labels. The four values are the labeler's output classes (S02 §3.1).
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

from chestxpg.evaluation.errors import EvaluationError
from chestxpg.vocab.vocabulary import Vocabulary

# The vocabulary's key for the label evaluator's tables (as `vocab._checks.LABEL_EVALUATOR`).
LABEL_EVALUATOR = "chexbert"
# The rule that decides the gate (spec §7.5); every other rule is a sensitivity analysis.
GATE_RULE = "primary"

_WHERE = f"evaluator_mappings.{LABEL_EVALUATOR}"


class LabelValue(StrEnum):
    """One label's value in a labeler output (S02 §3.1)."""

    BLANK = "blank"
    POSITIVE = "positive"
    NEGATIVE = "negative"
    UNCERTAIN = "uncertain"


_VALUE_NAMES = tuple(v.value for v in LabelValue)
_VALUES = ", ".join(_VALUE_NAMES)


class LabelTables(BaseModel):
    """The label evaluator's tables, in file order. Build with `from_vocabulary`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    all_labels: tuple[str, ...]
    gate_labels: tuple[str, ...]
    rules: dict[str, frozenset[LabelValue]]  # rule name -> the values that assert a label
    families: dict[str, tuple[str, ...]]  # family name -> its gate labels (D8)
    inverse_map: dict[str, tuple[str, ...]]  # label -> concept IDs (spec §7.2)
    strata_labels: tuple[str, ...]  # a reference asserting any of them is abnormal (§8.3)
    strata_asserted: frozenset[LabelValue]

    @classmethod
    def from_vocabulary(cls, vocabulary: Vocabulary) -> "LabelTables":
        """Read and check the tables. Raises `EvaluationError` for a missing or unusable table."""
        block = vocabulary.evaluator_mapping(LABEL_EVALUATOR)
        all_labels = tuple(block["all_labels"])  # all_labels, gate_labels and inverse_map are
        gate_labels = tuple(block["gate_labels"])  # checked by the vocabulary loader
        return cls(
            all_labels=all_labels,
            gate_labels=gate_labels,
            rules=_rules(_mapping(block, "assertion_rule")),
            families=_families(
                _mapping(block, "family_collapse_sensitivity"), all_labels, gate_labels
            ),
            inverse_map={k: tuple(v) for k, v in block["inverse_map"].items()},
            **_strata(_mapping(block, "strata"), all_labels),
        )

    def check_labels(self, labels: Mapping[str, Any]) -> dict[str, LabelValue]:
        """A labeler output as values, in label order. It must hold exactly the labeler's labels,
        each with one of the four values; raises `EvaluationError` naming the labels at fault."""
        missing = [label for label in self.all_labels if label not in labels]
        if missing:
            raise EvaluationError(f"labeler output lacks labels {missing}")
        unknown = sorted(str(label) for label in labels if label not in self.all_labels)
        if unknown:
            raise EvaluationError(f"labeler output has unknown labels {unknown}")
        checked: dict[str, LabelValue] = {}
        for label in self.all_labels:
            try:
                checked[label] = LabelValue(labels[label])
            except ValueError:
                raise EvaluationError(
                    f"labeler output for {label!r} is not one of {_VALUES}"
                ) from None
        return checked


def _mapping(block: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = block.get(key)
    if not isinstance(value, Mapping):
        raise EvaluationError(f"{_WHERE} has no {key} mapping")
    return value


def _values(raw: Any, where: str) -> list[LabelValue]:
    if not isinstance(raw, list):
        raise EvaluationError(f"{where} is not a list")
    unknown = [v for v in raw if v not in _VALUE_NAMES]
    if unknown:
        raise EvaluationError(f"{where} has values {unknown} that are not one of {_VALUES}")
    return [LabelValue(v) for v in raw]


def _rules(raw: Mapping[str, Any]) -> dict[str, frozenset[LabelValue]]:
    rules: dict[str, frozenset[LabelValue]] = {}
    for name, rule in raw.items():
        where = f"{_WHERE}.assertion_rule.{name}"
        if not isinstance(rule, Mapping) or set(rule) != {"asserted", "not_asserted"}:
            raise EvaluationError(f"{where} needs exactly asserted and not_asserted")
        asserted = _values(rule["asserted"], f"{where}.asserted")
        not_asserted = _values(rule["not_asserted"], f"{where}.not_asserted")
        if sorted(asserted + not_asserted) != sorted(LabelValue):
            raise EvaluationError(
                f"{where}: asserted and not_asserted must hold every value once ({_VALUES})"
            )
        rules[str(name)] = frozenset(asserted)
    if GATE_RULE not in rules:
        raise EvaluationError(f"{_WHERE}.assertion_rule has no {GATE_RULE!r} rule (the gate's)")
    return rules


def _families(
    raw: Mapping[str, Any], all_labels: tuple[str, ...], gate_labels: tuple[str, ...]
) -> dict[str, tuple[str, ...]]:
    families: dict[str, tuple[str, ...]] = {}
    seen: set[str] = set()
    for name, members in raw.items():
        where = f"{_WHERE}.family_collapse_sensitivity.{name}"
        if name in all_labels:
            raise EvaluationError(f"{where}: the family name {name!r} is a label")
        if not isinstance(members, list) or not members:
            raise EvaluationError(f"{where} is empty or not a list")
        for member in members:
            if member not in gate_labels:
                raise EvaluationError(f"{where}: {member!r} is not a gate label")
            if member in seen:
                raise EvaluationError(f"{where}: {member!r} is in two families")
            seen.add(member)
        families[str(name)] = tuple(members)
    return families


def _strata(raw: Mapping[str, Any], all_labels: tuple[str, ...]) -> dict[str, Any]:
    where = f"{_WHERE}.strata"
    keys = {"abnormal_if_any_asserted_in_reference", "asserted_means"}
    if set(raw) != keys:
        raise EvaluationError(f"{where} needs exactly {sorted(keys)}")
    labels = raw["abnormal_if_any_asserted_in_reference"]
    if not isinstance(labels, list) or not labels:
        raise EvaluationError(f"{where}.abnormal_if_any_asserted_in_reference is empty")
    unknown = [label for label in labels if label not in all_labels]
    if unknown:
        raise EvaluationError(f"{where} lists labels {unknown} the labeler does not have")
    return {
        "strata_labels": tuple(labels),
        "strata_asserted": frozenset(_values(raw["asserted_means"], f"{where}.asserted_means")),
    }
