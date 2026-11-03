"""Strict readers for the MIMIC-CXR-JPG and MIMIC-CXR files and reports (decision 0014).

Standard-library csv and gzip only. A missing column, a wrong number of fields, an ID that is
not digits, an unknown split or label value, or a duplicate key stops the run with
`DataFileError`: the file name, the line and the column, never the cell's value. Columns the
pipeline does not use are ignored. The assumptions about each format are listed in decision
0014.
"""

import csv
import gzip
import hashlib
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from chestxpg.data import layout
from chestxpg.data.errors import DataFileError
from chestxpg.data.hashing import study_hash

SPLIT_VALUES = frozenset({"train", "validate", "test"})
# The four label values of the CheXpert file, exactly as written; blank is "not mentioned".
LABEL_VALUES: dict[str, float | None] = {"1.0": 1.0, "0.0": 0.0, "-1.0": -1.0, "": None}

# Subject IDs are at least two digits (the path's pXX). A dicom_id goes into a path, so it may
# hold only these characters; its exact shape is not assumed.
_SUBJECT_ID = re.compile(r"[0-9]{2,}")
_STUDY_ID = re.compile(r"[0-9]+")
_DICOM_ID = re.compile(r"[0-9A-Za-z-]+")


@dataclass(frozen=True)
class ImageRow:
    dicom_id: str
    subject_id: str
    study_id: str
    view_position: str  # may be blank


@dataclass(frozen=True)
class SplitRow:
    dicom_id: str
    study_id: str
    subject_id: str
    split: str


@dataclass(frozen=True)
class LabelRow:
    subject_id: str
    study_id: str
    labels: dict[str, float | None]


@dataclass(frozen=True)
class StudyRow:
    subject_id: str
    study_id: str
    path: str


@dataclass(frozen=True)
class Report:
    text: str
    sha256: str  # of the raw file bytes


def _rows(path: Path, required: Iterable[str]) -> Iterator[tuple[int, dict[str, str]]]:
    """(line number, row) per data row of a gzipped CSV, after checking the header and each
    row's number of fields."""
    name = path.name
    try:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            header = reader.fieldnames
            if not header:
                raise DataFileError(f"{name}: no header row")
            missing = sorted(set(required) - set(header))
            if missing:
                raise DataFileError(f"{name}: missing columns {missing}")
            if len(set(header)) != len(header):
                raise DataFileError(f"{name}: a column name is repeated in the header")
            for row in reader:
                if None in row or None in row.values():
                    raise DataFileError(f"{name}: line {reader.line_num}: wrong number of fields")
                yield reader.line_num, row
    except FileNotFoundError:
        raise DataFileError(f"{name}: file not found") from None
    except (OSError, EOFError, UnicodeDecodeError, csv.Error) as e:
        raise DataFileError(f"{name}: cannot read the file ({type(e).__name__})") from None


def _checked(
    row: dict[str, str], column: str, pattern: re.Pattern[str], name: str, line: int
) -> str:
    value = row[column]
    if not pattern.fullmatch(value):
        raise DataFileError(f"{name}: line {line}: column {column!r}: unexpected value")
    return value


def _subject(row: dict[str, str], name: str, line: int) -> str:
    return _checked(row, "subject_id", _SUBJECT_ID, name, line)


def _study(row: dict[str, str], name: str, line: int) -> str:
    return _checked(row, "study_id", _STUDY_ID, name, line)


def _dicom(row: dict[str, str], name: str, line: int) -> str:
    return _checked(row, "dicom_id", _DICOM_ID, name, line)


def read_metadata(path: Path) -> list[ImageRow]:
    """One row per image. Raises `DataFileError` for a repeated dicom_id or a study with two
    subjects."""
    rows: list[ImageRow] = []
    seen: set[str] = set()
    subjects: dict[str, str] = {}
    name = path.name
    for line, row in _rows(path, ("dicom_id", "subject_id", "study_id", "ViewPosition")):
        dicom, subject, study = (
            _dicom(row, name, line),
            _subject(row, name, line),
            _study(row, name, line),
        )
        if dicom in seen:
            raise DataFileError(f"{name}: line {line}: dicom_id repeats an earlier row")
        seen.add(dicom)
        if subjects.setdefault(study, subject) != subject:
            raise DataFileError(f"{name}: line {line}: study_id has two subject_ids")
        rows.append(ImageRow(dicom, subject, study, row["ViewPosition"]))
    return rows


def read_split(path: Path) -> list[SplitRow]:
    """One row per image. Raises `DataFileError` for an unknown split, a repeated dicom_id, or a
    study whose rows disagree on the subject or the split."""
    rows: list[SplitRow] = []
    seen: set[str] = set()
    studies: dict[str, tuple[str, str]] = {}
    name = path.name
    for line, row in _rows(path, ("dicom_id", "study_id", "subject_id", "split")):
        dicom, study, subject = (
            _dicom(row, name, line),
            _study(row, name, line),
            _subject(row, name, line),
        )
        split = row["split"]
        if split not in SPLIT_VALUES:
            raise DataFileError(f"{name}: line {line}: column 'split': unexpected value")
        if dicom in seen:
            raise DataFileError(f"{name}: line {line}: dicom_id repeats an earlier row")
        seen.add(dicom)
        if studies.setdefault(study, (subject, split)) != (subject, split):
            raise DataFileError(
                f"{name}: line {line}: a study's rows disagree on its subject_id or split"
            )
        rows.append(SplitRow(dicom, study, subject, split))
    return rows


def read_chexpert(path: Path, label_columns: Sequence[str] | frozenset[str]) -> list[LabelRow]:
    """One row per study; `label_columns` must all be present. Raises `DataFileError` for a
    value outside 1.0, 0.0, -1.0 and blank, or a repeated study."""
    rows: list[LabelRow] = []
    seen: set[str] = set()
    name = path.name
    for line, row in _rows(path, ("subject_id", "study_id", *label_columns)):
        subject, study = _subject(row, name, line), _study(row, name, line)
        if study in seen:
            raise DataFileError(f"{name}: line {line}: study_id repeats an earlier row")
        seen.add(study)
        labels: dict[str, float | None] = {}
        for column in label_columns:
            if row[column] not in LABEL_VALUES:
                raise DataFileError(
                    f"{name}: line {line}: column {column!r}: not a documented label value"
                )
            labels[column] = LABEL_VALUES[row[column]]
        rows.append(LabelRow(subject, study, labels))
    return rows


def read_study_list(path: Path) -> list[StudyRow]:
    """One row per study. Raises `DataFileError` for a repeated study or a path off the
    documented layout."""
    rows: list[StudyRow] = []
    seen: set[str] = set()
    name = path.name
    for line, row in _rows(path, ("subject_id", "study_id", "path")):
        subject, study = _subject(row, name, line), _study(row, name, line)
        if study in seen:
            raise DataFileError(f"{name}: line {line}: study_id repeats an earlier row")
        seen.add(study)
        if row["path"] != layout.report_path(subject, study):
            raise DataFileError(f"{name}: line {line}: column 'path': not the documented layout")
        rows.append(StudyRow(subject, study, row["path"]))
    return rows


def read_report(
    reports_dir: Path, subject_id: str, study_id: str, hash_key: bytes
) -> Report | None:
    """The report's text and hash, or None if the file does not exist. Raises `DataFileError`
    for a report that cannot be read or is not UTF-8, naming the study by its hash only (an
    OSError's message would hold the path, and with it the IDs)."""
    try:
        raw = (reports_dir / layout.report_path(subject_id, study_id)).read_bytes()
    except FileNotFoundError:
        return None
    except OSError as e:
        raise DataFileError(
            f"report of study {study_hash(study_id, hash_key)}: cannot be read ({type(e).__name__})"
        ) from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise DataFileError(
            f"report of study {study_hash(study_id, hash_key)}: not valid UTF-8"
        ) from None
    return Report(text=text, sha256=hashlib.sha256(raw).hexdigest())
