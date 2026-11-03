"""Normal/abnormal strata (spec v0.7 §8.3, D11; decision 0014).

Abnormal: any of the 12 pathology labels positive or uncertain; otherwise normal. The labels are
read from the vocabulary (hard rule 1): every concept's CheXpert label except those of derived
concepts (No Finding) and device concepts (Support Devices), which leaves Pneumonia in. These
are not the vocabulary's 12 `gate_labels`, which keep Support Devices and drop Pneumonia.
"""

from collections.abc import Iterable
from enum import StrEnum
from typing import Protocol

from chestxpg.data.readers import LabelRow
from chestxpg.enums import ConceptKind
from chestxpg.vocab.vocabulary import Vocabulary

_NOT_PATHOLOGY_KINDS = frozenset({ConceptKind.DERIVED, ConceptKind.DEVICE})
# §8.3: positive or uncertain, as written in the CheXpert file.
_ABNORMAL_VALUES = frozenset({1.0, -1.0})


class Stratum(StrEnum):
    NORMAL = "normal"
    ABNORMAL = "abnormal"


class StrataSource(Protocol):
    """Where a study's stratum comes from. `name` is recorded in the manifest metadata."""

    name: str

    def stratum(self, study_id: str) -> Stratum | None:
        """The study's stratum, or None if the source has no labels for it."""
        ...


def chexpert_label_columns(vocabulary: Vocabulary) -> frozenset[str]:
    """Every CheXpert label a concept maps to: the label columns of the CheXpert file."""
    concepts = map(vocabulary.concept, vocabulary.concept_ids())
    return frozenset(c.chexpert_label for c in concepts if c.chexpert_label)


def pathology_labels(vocabulary: Vocabulary) -> frozenset[str]:
    """The labels that make a study abnormal (§8.3)."""
    concepts = [vocabulary.concept(c) for c in vocabulary.concept_ids()]
    left_out = {c.chexpert_label for c in concepts if c.kind in _NOT_PATHOLOGY_KINDS}
    return chexpert_label_columns(vocabulary) - left_out


class CheXpertFileStrata:
    """Strata from the dataset's CheXpert label file."""

    # DRAFT(spec§8.3): CheXpert-file strata until CheXbert runs. The spec runs CheXbert once on
    # the references; a source with the same `StrataSource` shape replaces this one.
    name = "chexpert-file"

    def __init__(self, rows: Iterable[LabelRow], pathology: frozenset[str]) -> None:
        self._strata = {
            row.study_id: Stratum.ABNORMAL
            if any(row.labels.get(label) in _ABNORMAL_VALUES for label in pathology)
            else Stratum.NORMAL
            for row in rows
        }

    def stratum(self, study_id: str) -> Stratum | None:
        return self._strata.get(study_id)
