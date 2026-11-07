"""Report files: report text keyed by study hash, in JSON Lines (decision 0015).

The format the report export (from run logs) and the reference export (from a manifest) write,
and the scoring script reads. Line 1 is the header: format and version, `kind` (generated or
reference), `label` (the arm, e.g. "D" or "F1", or "reference"), `machine_generated` with the
notice that generated text must carry (spec v0.7 §13 item 1), `simulated`, the number of
studies and the provenance. Every other line is one study, {"study_hash": ..., "text": ...}, in
study-hash order. Readers are strict; errors name the side and the line, never a value.

These files hold dataset-derived text: they are written outside the repository only.
"""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from chestxpg.data.errors import DataFileError

FORMAT = "chestxpg-reports"
VERSION = 1
REFERENCE_LABEL = "reference"
MACHINE_GENERATED_NOTICE = (
    "Machine-generated findings from a research system. Not a medical device; "
    "not for diagnosis or any clinical decision."
)
LABEL_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$"
_STUDY_HASH = re.compile(r"[0-9a-f]{64}")
_STUDY_KEYS = {"study_hash", "text"}


class ReportKind(StrEnum):
    GENERATED = "generated"
    REFERENCE = "reference"


class ReportFileHeader(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    format: Literal["chestxpg-reports"] = "chestxpg-reports"  # FORMAT
    version: Literal[1] = 1  # VERSION
    kind: ReportKind
    label: str = Field(pattern=LABEL_PATTERN)
    machine_generated: bool
    notice: str | None = None
    simulated: bool | None = None  # generated text from scripted backends; None: not recorded
    studies: int = Field(ge=1)
    source: dict[str, str | int | bool | None]  # provenance; no IDs, no paths

    @model_validator(mode="after")
    def _check_kind(self) -> "ReportFileHeader":
        if self.kind is ReportKind.GENERATED:
            if not self.machine_generated or self.notice != MACHINE_GENERATED_NOTICE:
                raise ValueError("generated text is labelled machine-generated, with the notice")
            if self.label == REFERENCE_LABEL:
                raise ValueError(f"{REFERENCE_LABEL!r} is not an arm")
        elif self.machine_generated or self.label != REFERENCE_LABEL or self.simulated is not None:
            raise ValueError(
                f"a reference file is not machine-generated, has the label {REFERENCE_LABEL!r} "
                "and no simulated flag"
            )
        return self


@dataclass(frozen=True)
class ReportFile:
    header: ReportFileHeader
    texts: dict[str, str]  # study hash -> text, in file order
    sha256: str  # of the bytes read


def write_report_file(path: Path, header: ReportFileHeader, texts: Mapping[str, str]) -> str:
    """Write the file, studies in hash order, the same bytes on every platform; returns its
    SHA-256. Raises `DataFileError` for an existing file, a header that does not count the
    studies, or a key that is not a study hash."""
    if path.exists():
        raise DataFileError(f"{path.name}: already exists")
    if header.studies != len(texts):
        raise DataFileError(f"the header counts {header.studies} studies, not {len(texts)}")
    if not all(isinstance(h, str) and _STUDY_HASH.fullmatch(h) for h in texts):
        raise DataFileError("a key is not a study hash (64 lowercase hex digits)")
    lines = [json.dumps(header.model_dump(mode="json"), ensure_ascii=False)]
    lines += [
        json.dumps({"study_hash": h, "text": texts[h]}, ensure_ascii=False) for h in sorted(texts)
    ]
    content = ("\n".join(lines) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:  # never replace a file made meanwhile
        handle.write(content)
    return hashlib.sha256(content).hexdigest()


def read_report_file(path: Path, side: str) -> ReportFile:
    """Read one report file. A byte order mark is ignored; lines end at "\\n" only (an optional
    "\\r" before it is dropped), since JSON text may hold other line separators unescaped.
    Raises `DataFileError` naming `side` and the line."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise DataFileError(f"{side}: file not found") from None
    except OSError as error:
        raise DataFileError(f"{side}: cannot be read ({type(error).__name__})") from None
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DataFileError(f"{side}: not UTF-8") from None
    lines = content.split("\n")
    if lines[-1] == "":
        lines.pop()
    if not lines:
        raise DataFileError(f"{side}: no header line")
    header = _header(lines[0].removesuffix("\r"), side)
    texts: dict[str, str] = {}
    first_line: dict[str, int] = {}
    for number, raw_line in enumerate(lines[1:], start=2):
        study, text = _study(raw_line.removesuffix("\r"), f"{side}: line {number}")
        if study in first_line:
            earlier = first_line[study]
            raise DataFileError(f"{side}: line {number}: study_hash repeats line {earlier}")
        first_line[study] = number
        texts[study] = text
    if len(texts) != header.studies:
        raise DataFileError(
            f"{side}: the header counts {header.studies} studies, the file holds {len(texts)}"
        )
    return ReportFile(header=header, texts=texts, sha256=hashlib.sha256(raw).hexdigest())


def _header(line: str, side: str) -> ReportFileHeader:
    try:
        return ReportFileHeader.model_validate(json.loads(line))
    except (json.JSONDecodeError, ValidationError):
        raise DataFileError(f"{side}: line 1: not a {FORMAT} header (version {VERSION})") from None


def _study(line: str, where: str) -> tuple[str, str]:
    try:
        record: Any = json.loads(line)
    except json.JSONDecodeError:
        raise DataFileError(f"{where}: not JSON") from None
    if not isinstance(record, dict):
        raise DataFileError(f"{where}: not a JSON object")
    if set(record) != _STUDY_KEYS:
        raise DataFileError(f"{where}: needs exactly the keys study_hash and text")
    study, text = record["study_hash"], record["text"]
    if not isinstance(study, str) or not _STUDY_HASH.fullmatch(study):
        raise DataFileError(f"{where}: study_hash is not 64 lowercase hex digits")
    if not isinstance(text, str):
        raise DataFileError(f"{where}: text is not a string")
    return study, text
