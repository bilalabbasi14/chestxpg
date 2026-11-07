"""Strata from CheXbert labels of the references (spec v0.7 §8.3, D11; decisions 0014, 0015).

Abnormal if any of the vocabulary's strata labels is asserted on the reference (its
`strata.asserted_means`: positive or uncertain); otherwise normal. `CheXbertStrata` has the
shape of the M0 pipeline's `StrataSource`, so it replaces the CheXpert-file source when real
labels exist. Studies are keyed by study ID, as the pipeline asks for them.
"""

from collections.abc import Mapping
from typing import Any

from chestxpg.data.strata import Stratum
from chestxpg.evaluation.checkpoints import CheckpointPin
from chestxpg.evaluation.chexbert import CheXbertLabeler
from chestxpg.evaluation.labels import LabelTables

STRATA_SOURCE_NAME = "chexbert-references"


class CheXbertStrata:
    """A `StrataSource`. Its `name`, recorded in the manifest metadata, carries the checkpoint's
    SHA-256 when pinned, and ends in `-simulated` when the labels are not a real model's."""

    def __init__(
        self,
        labels_by_study: Mapping[str, Mapping[str, Any]],
        tables: LabelTables,
        *,
        checkpoint: CheckpointPin | None = None,
        simulated: bool = False,
    ) -> None:
        self.checkpoint = checkpoint
        simulated = simulated or checkpoint is None
        self.name = (
            STRATA_SOURCE_NAME
            + (f"@{checkpoint.sha256}" if checkpoint else "")
            + ("-simulated" if simulated else "")
        )
        strata_labels, asserting = tables.strata_labels, tables.strata_asserted
        self._strata: dict[str, Stratum] = {}
        for study_id, labels in labels_by_study.items():
            checked = tables.check_labels(labels)
            abnormal = any(checked[label] in asserting for label in strata_labels)
            self._strata[study_id] = Stratum.ABNORMAL if abnormal else Stratum.NORMAL

    def stratum(self, study_id: str) -> Stratum | None:
        return self._strata.get(study_id)


def chexbert_strata(labeler: CheXbertLabeler, references: Mapping[str, str]) -> CheXbertStrata:
    """Label the references (study ID -> Findings text) in one batch and build the source."""
    studies = list(references)
    labelled = labeler.label([references[s] for s in studies])
    return CheXbertStrata(
        dict(zip(studies, labelled, strict=True)),
        labeler.tables,
        checkpoint=labeler.checkpoint,
        simulated=labeler.simulated,
    )
