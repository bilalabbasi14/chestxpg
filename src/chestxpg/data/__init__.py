"""The M0 data pipeline for MIMIC-CXR: readers, frontal image choice, Findings extraction, study
hashing, strata, splits by patient, the inclusion flow and the output files (spec v0.7 §8,
§12.3, §12.4; MIMIC-CXR as primary dataset by researcher decision 2026-11-04; decision 0014).
"""

from chestxpg.data.errors import DataFileError, DataIntegrityError
from chestxpg.data.findings import Findings, FindingsStatus, extract_findings
from chestxpg.data.hashing import TEST_HASH_KEY, file_sha256, load_hash_key, study_hash
from chestxpg.data.pipeline import Prepared, prepare
from chestxpg.data.splits import CONFIRM_SIZE, PILOT_SIZE, Splits, Study, assign_splits
from chestxpg.data.strata import (
    CheXpertFileStrata,
    StrataSource,
    Stratum,
    chexpert_label_columns,
    pathology_labels,
)

__all__ = [
    "CONFIRM_SIZE",
    "PILOT_SIZE",
    "TEST_HASH_KEY",
    "CheXpertFileStrata",
    "DataFileError",
    "DataIntegrityError",
    "Findings",
    "FindingsStatus",
    "Prepared",
    "Splits",
    "StrataSource",
    "Stratum",
    "Study",
    "assign_splits",
    "chexpert_label_columns",
    "extract_findings",
    "file_sha256",
    "load_hash_key",
    "pathology_labels",
    "prepare",
    "study_hash",
]
