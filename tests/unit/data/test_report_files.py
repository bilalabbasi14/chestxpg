"""Report files (decision 0015): the JSON Lines format the two exports write and the scoring
script reads. Line 1 is a header (format, kind, label, machine-generated flag and notice,
provenance); every other line is one study, {"study_hash", "text"}, in study-hash order."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from chestxpg.data import DataFileError
from chestxpg.data.report_files import (
    MACHINE_GENERATED_NOTICE,
    REFERENCE_LABEL,
    ReportFileHeader,
    ReportKind,
    read_report_file,
    write_report_file,
)

H1, H2 = f"{1:064x}", f"{2:064x}"
SENTINEL = "zzsentinel"


def generated(**changes: Any) -> ReportFileHeader:
    fields: dict[str, Any] = {
        "kind": ReportKind.GENERATED,
        "label": "D",
        "machine_generated": True,
        "notice": MACHINE_GENERATED_NOTICE,
        "simulated": True,
        "studies": 2,
        "source": {"run_id": "run-1"},
    }
    return ReportFileHeader(**(fields | changes))


def reference(**changes: Any) -> ReportFileHeader:
    fields: dict[str, Any] = {
        "kind": ReportKind.REFERENCE,
        "label": REFERENCE_LABEL,
        "machine_generated": False,
        "studies": 2,
        "source": {"manifest": "manifest_test.csv"},
    }
    return ReportFileHeader(**(fields | changes))


TEXTS = {H2: f"{SENTINEL} two", H1: f"{SENTINEL} one"}


def test_a_file_is_a_header_then_one_study_per_line_in_hash_order(tmp_path: Path) -> None:
    path = tmp_path / "generated.jsonl"

    digest = write_report_file(path, generated(), TEXTS)

    lines = path.read_bytes().decode("utf-8").split("\n")
    assert lines[-1] == ""
    header, first, second = (json.loads(line) for line in lines[:-1])
    assert header["format"] == "chestxpg-reports" and header["version"] == 1
    assert header["machine_generated"] is True
    assert header["notice"] == MACHINE_GENERATED_NOTICE
    assert (first["study_hash"], second["study_hash"]) == (H1, H2)
    assert digest == hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_written_file_reads_back(tmp_path: Path) -> None:
    path = tmp_path / "reference.jsonl"
    write_report_file(path, reference(), TEXTS)

    read = read_report_file(path, "reference")

    assert read.header == reference()
    assert read.texts == {H1: TEXTS[H1], H2: TEXTS[H2]}
    assert read.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_bytes_do_not_depend_on_the_input_order(tmp_path: Path) -> None:
    one, two = tmp_path / "one.jsonl", tmp_path / "two.jsonl"
    write_report_file(one, generated(), TEXTS)
    write_report_file(two, generated(), dict(reversed(list(TEXTS.items()))))

    assert one.read_bytes() == two.read_bytes()


def test_an_existing_file_is_never_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "out.jsonl"
    path.write_text("earlier", encoding="utf-8")

    with pytest.raises(DataFileError, match="already exists"):
        write_report_file(path, generated(), TEXTS)
    assert path.read_text(encoding="utf-8") == "earlier"


def test_the_header_must_count_the_studies(tmp_path: Path) -> None:
    with pytest.raises(DataFileError, match="2"):
        write_report_file(tmp_path / "out.jsonl", generated(studies=3), TEXTS)


# ---------------------------------------------------------------------------
# headers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"machine_generated": False},  # generated text is always labelled machine-generated
        {"notice": None},
        {"notice": "Reports."},
        {"label": "has space"},
        {"label": ""},
        {"studies": 0},
    ],
)
def test_a_generated_header_must_be_labelled_machine_generated(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        generated(**changes)


@pytest.mark.parametrize(
    "changes",
    [{"machine_generated": True}, {"label": "D"}, {"simulated": True}],
)
def test_a_reference_header_is_not_machine_generated(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        reference(**changes)


# ---------------------------------------------------------------------------
# reading is strict and names the side and the line, never a value
# ---------------------------------------------------------------------------


def _header_line(header: ReportFileHeader) -> str:
    return json.dumps(header.model_dump(mode="json"))


def _study(study_hash: str, text: Any = f"{SENTINEL} text") -> str:
    return json.dumps({"study_hash": study_hash, "text": text})


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        ([], "no header"),
        (["not json"], "line 1"),
        ([json.dumps({"format": "other"})], "line 1"),
        ([_header_line(generated(studies=1))], "1 studies"),
        ([_header_line(generated(studies=1)), "not json"], "line 2"),
        ([_header_line(generated(studies=1)), '["a list"]'], "line 2"),
        ([_header_line(generated(studies=1)), json.dumps({"study_hash": H1})], "line 2"),
        ([_header_line(generated(studies=1)), _study("70000001")], "study_hash"),
        ([_header_line(generated(studies=1)), _study(H1 + "\n")], "study_hash"),
        ([_header_line(generated(studies=1)), _study(H1, 7)], "text"),
        ([_header_line(generated(studies=2)), _study(H1), _study(H1)], "line 3"),
        ([_header_line(generated(studies=1)), _study(H1), ""], "line 3"),
    ],
)
def test_a_malformed_file_is_refused_by_line(
    tmp_path: Path, lines: list[str], message: str
) -> None:
    path = tmp_path / "in.jsonl"
    path.write_bytes(("\n".join(lines) + "\n" if lines else "").encode("utf-8"))

    with pytest.raises(DataFileError, match=message) as caught:
        read_report_file(path, "generated")

    assert str(caught.value).startswith("generated")
    assert SENTINEL not in str(caught.value) and str(tmp_path) not in str(caught.value)


def test_a_missing_file_is_named_by_its_side(tmp_path: Path) -> None:
    with pytest.raises(DataFileError, match="reference: file not found") as caught:
        read_report_file(tmp_path / "missing.jsonl", "reference")

    assert str(tmp_path) not in str(caught.value)


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_lines_end_at_a_newline_only(tmp_path: Path, newline: bytes) -> None:
    """A line separator inside a text (U+2028, valid unescaped in JSON) is part of the text;
    a byte order mark is ignored."""
    text = f"{SENTINEL} one\u2028two"
    lines = [
        _header_line(generated(studies=1)),
        json.dumps({"study_hash": H1, "text": text}, ensure_ascii=False),
    ]
    path = tmp_path / "in.jsonl"
    path.write_bytes(b"\xef\xbb\xbf" + newline.join(s.encode("utf-8") for s in lines) + newline)

    assert read_report_file(path, "generated").texts == {H1: text}
