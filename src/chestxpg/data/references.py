"""The reference Findings export (decisions 0014 amendment, 0015): for the studies of one split
manifest, each report's Findings section, in a report file keyed by study hash.

It reads the manifest written by `prepare`, checks every row's study hash against the key, and
reads and extracts each report as the pipeline does. The pipeline itself still writes no text;
this is a separate command (scripts/export_references.py), run when the references are scored.
"""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from chestxpg.data import layout
from chestxpg.data.errors import DataFileError
from chestxpg.data.findings import FindingsStatus, extract_findings
from chestxpg.data.hashing import file_sha256, study_hash
from chestxpg.data.outputs import MANIFEST_COLUMNS
from chestxpg.data.readers import _DICOM_ID, _STUDY_ID, _SUBJECT_ID, read_report
from chestxpg.data.report_files import (
    REFERENCE_LABEL,
    ReportFileHeader,
    ReportKind,
    write_report_file,
)

DATASET = "MIMIC-CXR 2.1.0"
_HASH_SCHEME = "hmac-sha256"
_STUDY_HASH = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class ManifestRow:
    study_hash: str
    subject_id: str
    study_id: str
    dicom_id: str
    image_path: str  # relative to the JPG directory (the P0 runner, decision 0018)


@dataclass(frozen=True)
class ReferenceExport:
    studies: int
    manifest_sha256: str
    output_sha256: str


def read_manifest(path: Path) -> list[ManifestRow]:
    """The studies of a split manifest, in manifest order. Strict: the columns `prepare`
    writes, valid IDs and hashes, the documented report and image paths, no repeated study.
    Errors name the file and the line, never a value."""
    name = path.name
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle, strict=True)
            header = next(reader, None)
            if header is None or tuple(header) != MANIFEST_COLUMNS:
                raise DataFileError(f"{name}: not the manifest columns {list(MANIFEST_COLUMNS)}")
            rows: list[ManifestRow] = []
            seen: set[str] = set()
            for line, values in enumerate(reader, start=2):
                rows.append(_row(values, name, line))
                if rows[-1].study_id in seen:
                    raise DataFileError(f"{name}: line {line}: the study repeats an earlier row")
                seen.add(rows[-1].study_id)
    except FileNotFoundError:
        raise DataFileError(f"{name}: file not found") from None
    except (UnicodeDecodeError, csv.Error):
        raise DataFileError(f"{name}: not a UTF-8 CSV file") from None
    if not rows:
        raise DataFileError(f"{name}: no studies")
    return rows


def _row(values: list[str], name: str, line: int) -> ManifestRow:
    where = f"{name}: line {line}"
    if len(values) != len(MANIFEST_COLUMNS):
        raise DataFileError(f"{where}: {len(values)} fields, not {len(MANIFEST_COLUMNS)}")
    row = dict(zip(MANIFEST_COLUMNS, values, strict=True))
    for column, pattern in (
        ("study_hash", _STUDY_HASH),
        ("subject_id", _SUBJECT_ID),
        ("study_id", _STUDY_ID),
        ("dicom_id", _DICOM_ID),
    ):
        if not pattern.fullmatch(row[column]):
            raise DataFileError(f"{where}: column {column!r} is not valid")
    if row["report_path"] != layout.report_path(row["subject_id"], row["study_id"]):
        raise DataFileError(f"{where}: column 'report_path' is not the documented layout")
    image = layout.image_path(row["subject_id"], row["study_id"], row["dicom_id"])
    if row["image_path"] != image:
        raise DataFileError(f"{where}: column 'image_path' is not the documented layout")
    return ManifestRow(
        study_hash=row["study_hash"],
        subject_id=row["subject_id"],
        study_id=row["study_id"],
        dicom_id=row["dicom_id"],
        image_path=row["image_path"],
    )


def export_references(
    manifest: Path,
    reports_dir: Path,
    out: Path,
    hash_key: bytes,
    *,
    limit: int | None = None,
    offset: int | None = None,
) -> ReferenceExport:
    """Write the Findings of the manifest's studies to `out`: all of them, or the `limit`
    studies after the first `offset` in manifest order, the selection `scripts/run_pilot.py
    --offset --limit` runs. Raises `ValueError` for a limit below 1 or an offset below 0, and
    `DataFileError` for an existing output, an offset past the manifest, a hash the key does
    not give (checked for every row, the unselected ones too, before any report is read), or a
    report that is missing or no longer gives a Findings section."""
    if limit is not None and limit < 1:
        raise ValueError("limit must be at least 1")
    if offset is not None and offset < 0:
        raise ValueError("offset must be at least 0")
    if out.exists():
        raise DataFileError(f"{out.name}: already exists")
    rows = read_manifest(manifest)
    start = offset or 0
    if start >= len(rows):
        raise DataFileError(f"{manifest.name}: offset {start} is past its {len(rows)} studies")
    for line, row in enumerate(rows, start=2):
        if study_hash(row.study_id, hash_key) != row.study_hash:
            raise DataFileError(
                f"{manifest.name}: line {line}: the study hash does not match the key"
            )
    texts: dict[str, str] = {}
    for row in rows[start : None if limit is None else start + limit]:
        report = read_report(reports_dir, row.subject_id, row.study_id, hash_key)
        if report is None:
            raise DataFileError(f"report of study {row.study_hash}: not found")
        findings = extract_findings(report.text)
        if findings.status is not FindingsStatus.OK or findings.text is None:
            raise DataFileError(
                f"report of study {row.study_hash}: no usable Findings ({findings.status.value})"
            )
        texts[row.study_hash] = findings.text
    manifest_sha256 = file_sha256(manifest)
    source: dict[str, str | int | bool | None] = {
        "dataset": DATASET,
        "section": "Findings",
        "manifest": manifest.name,
        "manifest_sha256": manifest_sha256,
        "study_hash": _HASH_SCHEME,
    }
    if offset is not None:
        source["offset"] = offset  # studies skipped before the selection; absent when none
    if limit is not None:
        source["first"] = limit  # how many studies were taken; absent when all
    header = ReportFileHeader(
        kind=ReportKind.REFERENCE,
        label=REFERENCE_LABEL,
        machine_generated=False,
        studies=len(texts),
        source=source,
    )
    output_sha256 = write_report_file(out, header, texts)
    return ReferenceExport(
        studies=len(texts), manifest_sha256=manifest_sha256, output_sha256=output_sha256
    )
