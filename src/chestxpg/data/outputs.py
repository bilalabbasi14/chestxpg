"""The M0 output files (spec v0.7 §8.2, §8.4, §12.4; decision 0014).

Per-split manifests, the inclusion-flow table, the image download lists and the metadata file
that pins them. They hold IDs, paths, strata, counts and hashes, never report text. Bytes do
not depend on the run or the platform (LF line endings, sorted JSON keys, no timestamp).
"""

import csv
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from chestxpg.data import layout
from chestxpg.data.errors import DataFileError
from chestxpg.data.flow import FlowRow
from chestxpg.data.hashing import study_hash
from chestxpg.data.splits import Study

MANIFEST_FILES = {
    "pilot": "manifest_pilot.csv",
    "confirm": "manifest_confirm.csv",
    "test": "manifest_test.csv",
    "pool": "manifest_pool.csv",
}
METADATA_FILE = "manifest_metadata.json"
FLOW_FILE = "inclusion_flow.csv"
IMAGE_LIST_FILE = "images_pilot_confirm_test.txt"
POOL_IMAGE_LIST_FILE = "images_pool.txt"
ALL_FILES = (
    *MANIFEST_FILES.values(),
    METADATA_FILE,
    FLOW_FILE,
    IMAGE_LIST_FILE,
    POOL_IMAGE_LIST_FILE,
)

MANIFEST_COLUMNS = (
    "position",
    "study_hash",
    "subject_id",
    "study_id",
    "dicom_id",
    "image_path",
    "report_path",
    "stratum",
    "official_split",
)


def refuse_existing(out_dir: Path) -> None:
    """A second run must never silently replace the split behind a hashed manifest (§12.4)."""
    for name in ALL_FILES:
        if (out_dir / name).exists():
            raise DataFileError(f"{name}: already exists in the output directory")


def _image_path(study: Study) -> str:
    return layout.image_path(study.subject_id, study.study_id, study.dicom_id)


def write_manifest(path: Path, studies: Iterable[Study], hash_key: bytes) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(MANIFEST_COLUMNS)
        for position, study in enumerate(studies, start=1):
            writer.writerow(
                (
                    position,
                    study_hash(study.study_id, hash_key),
                    study.subject_id,
                    study.study_id,
                    study.dicom_id,
                    _image_path(study),
                    layout.report_path(study.subject_id, study.study_id),
                    study.stratum.value,
                    study.official_split,
                )
            )


def write_flow(path: Path, rows: Iterable[FlowRow]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("step", "reason", "removed", "remaining"))
        for row in rows:
            writer.writerow((row.step, row.reason, row.removed, row.remaining))


def write_image_list(path: Path, studies: Iterable[Study]) -> None:
    """JPG paths relative to the JPG directory, one per line: `wget -i <list>
    --base=<MIMIC-CXR-JPG root URL>`."""
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.writelines(f"{_image_path(study)}\n" for study in studies)


def write_metadata(path: Path, metadata: dict[str, Any]) -> None:
    text = json.dumps(metadata, indent=2, sort_keys=True) + "\n"
    path.write_bytes(text.encode("utf-8"))
