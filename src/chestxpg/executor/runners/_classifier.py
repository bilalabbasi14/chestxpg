"""Loader for the classifier label -> concept table that SECOND_READ uses (spec §9.2, §20 #39;
decisions 0010, 0012, 0019). The table lives in a committed config file, never in code, and
maps at most one label to each concept:

    labels:
      <classifier label>:
        concept: <active vocabulary concept ID>
        threshold: <number in [0, 1]>
"""

from pathlib import Path
from typing import Any

import yaml

from chestxpg.executor.runners._config import ClassifierLabel
from chestxpg.vocab.vocabulary import Vocabulary

# The table; its thresholds were chosen on PILOT (spec v0.8 §20 #39, decided 2026-11-24).
DEFAULT_CLASSIFIER_TABLE = Path("config") / "classifier_table.yaml"
_ROW_KEYS = {"concept", "threshold"}


class ClassifierTableError(ValueError):
    pass


def load_classifier_table(path: Path, vocabulary: Vocabulary) -> dict[str, ClassifierLabel]:
    """The table as `RunnerConfig.classifier_table`. Every concept must be active in
    `vocabulary`; every threshold a number in [0, 1]."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise ClassifierTableError(f"cannot read classifier table {path}: {e}") from e
    try:
        data: Any = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ClassifierTableError(f"{path}: cannot parse YAML: {e}") from None
    if not isinstance(data, dict) or set(data) != {"labels"}:
        raise ClassifierTableError(f"{path}: needs exactly the top-level key 'labels'")
    labels = data["labels"]
    if not isinstance(labels, dict) or not labels:
        raise ClassifierTableError(f"{path}: no labels")
    active = set(vocabulary.active_concept_ids())
    table: dict[str, ClassifierLabel] = {}
    labels_of: dict[str, str] = {}  # concept -> its label: one each (decision 0019)
    for label, row in labels.items():
        where = f"{path}: label {label!r}"
        if not isinstance(label, str) or not label.strip():
            raise ClassifierTableError(f"{path}: label {label!r} is not a non-empty string")
        if not isinstance(row, dict) or not set(row) >= _ROW_KEYS:
            raise ClassifierTableError(f"{where}: needs concept and threshold")
        if set(row) != _ROW_KEYS:
            raise ClassifierTableError(f"{where}: unexpected keys {sorted(set(row) - _ROW_KEYS)}")
        concept, threshold = row["concept"], row["threshold"]
        if concept not in active:
            raise ClassifierTableError(f"{where}: {concept!r} is not an active concept")
        if concept in labels_of:
            raise ClassifierTableError(
                f"{where}: {concept!r} is already mapped by label {labels_of[concept]!r}; "
                "one label per concept, since SECOND_READ keeps one verdict per concept"
            )
        labels_of[concept] = label
        if isinstance(threshold, bool) or not isinstance(threshold, int | float):
            raise ClassifierTableError(f"{where}: threshold must be a number")
        if not 0 <= threshold <= 1:
            raise ClassifierTableError(f"{where}: threshold {threshold} is outside [0, 1]")
        table[label] = ClassifierLabel(concept=concept, threshold=float(threshold))
    return table
