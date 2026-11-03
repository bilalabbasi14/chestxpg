"""Readers for the MIMIC-CXR files and reports (decision 0014): strict, and their errors name
files, lines and columns, never a cell value."""

import importlib.util
import re
import sys
from pathlib import Path

import pytest

from chestxpg.data import TEST_HASH_KEY, errors, readers
from tests.fakes.mimic import (
    CHEXPERT_FILE,
    LABELS,
    METADATA_FILE,
    MIMIC_FIXTURES,
    SPLIT_FILE,
    STUDY_LIST_FILE,
    DataDirs,
    install_fixture,
    write_gz,
)

DataFileError = errors.DataFileError


@pytest.fixture
def dirs(tmp_path: Path) -> DataDirs:
    return install_fixture(tmp_path / "data")


def _plain(name: str) -> str:
    return (MIMIC_FIXTURES / name.removesuffix(".gz")).read_text(encoding="utf-8")


def test_fixture_files_match_their_builder(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "build_mimic_fixtures", MIMIC_FIXTURES / "build_fixtures.py"
    )
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = builder
    spec.loader.exec_module(builder)
    written = builder.build(tmp_path)

    assert written
    for path in written:
        assert path.read_bytes() == (MIMIC_FIXTURES / path.relative_to(tmp_path)).read_bytes(), path


# ---------------------------------------------------------------------------
# metadata
# ---------------------------------------------------------------------------


def test_read_metadata_returns_image_rows(dirs: DataDirs) -> None:
    rows = readers.read_metadata(dirs.jpg / METADATA_FILE)

    first = rows[0]
    assert len(rows) == 28
    assert (first.subject_id, first.study_id, first.view_position) == (
        "90000001",
        "70000001",
        "LATERAL",
    )
    assert re.fullmatch(r"[0-9a-f-]+", first.dicom_id)


def test_metadata_needs_only_its_used_columns_and_keeps_a_blank_view(tmp_path: Path) -> None:
    path = write_gz(
        tmp_path / METADATA_FILE,
        "dicom_id,subject_id,study_id,ViewPosition\nabc-1,90000001,70000001,\n",
    )

    (row,) = readers.read_metadata(path)
    assert row.view_position == ""


def test_metadata_rejects_a_study_with_two_subjects(tmp_path: Path) -> None:
    path = write_gz(
        tmp_path / METADATA_FILE,
        "dicom_id,subject_id,study_id,ViewPosition\n"
        "abc-1,90000001,70000001,PA\nabc-2,90000002,70000001,AP\n",
    )

    with pytest.raises(DataFileError, match="line 3"):
        readers.read_metadata(path)


def test_metadata_rejects_a_duplicate_dicom_id(tmp_path: Path) -> None:
    path = write_gz(
        tmp_path / METADATA_FILE,
        "dicom_id,subject_id,study_id,ViewPosition\n"
        "abc-1,90000001,70000001,PA\nabc-1,90000001,70000001,AP\n",
    )

    with pytest.raises(DataFileError, match="line 3"):
        readers.read_metadata(path)


# ---------------------------------------------------------------------------
# split
# ---------------------------------------------------------------------------


def test_read_split_returns_rows(dirs: DataDirs) -> None:
    rows = readers.read_split(dirs.jpg / SPLIT_FILE)

    assert {r.split for r in rows} == {"train", "validate", "test"}
    assert all(r.dicom_id and r.subject_id and r.study_id for r in rows)


@pytest.mark.parametrize("value", ["val", "TEST", "", "dev"])
def test_split_rejects_an_unknown_value(tmp_path: Path, value: str) -> None:
    path = write_gz(
        tmp_path / SPLIT_FILE,
        f"dicom_id,study_id,subject_id,split\nabc-1,70000001,90000001,{value}\n",
    )

    with pytest.raises(DataFileError, match=r"line 2.*split"):
        readers.read_split(path)


def test_split_rejects_a_study_in_two_splits(tmp_path: Path) -> None:
    path = write_gz(
        tmp_path / SPLIT_FILE,
        "dicom_id,study_id,subject_id,split\n"
        "abc-1,70000001,90000001,train\nabc-2,70000001,90000001,test\n",
    )

    with pytest.raises(DataFileError, match="line 3"):
        readers.read_split(path)


# ---------------------------------------------------------------------------
# chexpert
# ---------------------------------------------------------------------------


def test_read_chexpert_parses_the_four_label_values(tmp_path: Path) -> None:
    header = "subject_id,study_id,A,B,C,D\n"
    path = write_gz(tmp_path / CHEXPERT_FILE, header + "90000001,70000001,1.0,0.0,-1.0,\n")

    (row,) = readers.read_chexpert(path, ["A", "B", "C", "D"])
    assert (row.subject_id, row.study_id) == ("90000001", "70000001")
    assert row.labels == {"A": 1.0, "B": 0.0, "C": -1.0, "D": None}


def test_read_chexpert_reads_the_fixture(dirs: DataDirs) -> None:
    rows = readers.read_chexpert(dirs.jpg / CHEXPERT_FILE, LABELS)

    assert len(rows) == 24
    assert set(rows[0].labels) == set(LABELS)


def test_chexpert_requires_every_label_column(tmp_path: Path) -> None:
    path = write_gz(tmp_path / CHEXPERT_FILE, "subject_id,study_id,A\n90000001,70000001,1.0\n")

    with pytest.raises(DataFileError, match=r"missing columns.*'B'"):
        readers.read_chexpert(path, ["A", "B"])


@pytest.mark.parametrize("value", ["1", "2.0", "yes", "-1", "1.00"])
def test_chexpert_rejects_any_other_label_value(tmp_path: Path, value: str) -> None:
    path = write_gz(tmp_path / CHEXPERT_FILE, f"subject_id,study_id,A\n90000001,70000001,{value}\n")

    with pytest.raises(DataFileError, match=r"line 2.*'A'") as exc:
        readers.read_chexpert(path, ["A"])
    assert value not in str(exc.value).split("line 2")[1].replace("'A'", "")


def test_chexpert_rejects_a_duplicate_study(tmp_path: Path) -> None:
    path = write_gz(
        tmp_path / CHEXPERT_FILE,
        "subject_id,study_id,A\n90000001,70000001,1.0\n90000001,70000001,0.0\n",
    )

    with pytest.raises(DataFileError, match="line 3"):
        readers.read_chexpert(path, ["A"])


# ---------------------------------------------------------------------------
# study list and reports
# ---------------------------------------------------------------------------


def test_read_study_list_returns_rows(dirs: DataDirs) -> None:
    rows = readers.read_study_list(dirs.reports / STUDY_LIST_FILE)

    assert len(rows) == 24
    assert rows[0].path == "files/p90/p90000001/s70000001.txt"


def test_study_list_rejects_a_path_off_the_documented_layout(tmp_path: Path) -> None:
    path = write_gz(
        tmp_path / STUDY_LIST_FILE,
        "subject_id,study_id,path\n90000001,70000001,reports/s70000001.txt\n",
    )

    with pytest.raises(DataFileError, match=r"line 2.*'path'"):
        readers.read_study_list(path)


def test_read_report_returns_text_and_a_hash(dirs: DataDirs) -> None:
    report = readers.read_report(dirs.reports, "90000001", "70000001", TEST_HASH_KEY)

    assert "FINDINGS:" in report.text
    assert re.fullmatch(r"[0-9a-f]{64}", report.sha256)


def test_read_report_of_a_missing_file_is_none(dirs: DataDirs) -> None:
    assert readers.read_report(dirs.reports, "90000016", "70000018", TEST_HASH_KEY) is None


def test_report_that_is_not_utf8_is_an_error_without_ids(dirs: DataDirs) -> None:
    path = dirs.reports / "files" / "p90" / "p90000001" / "s70000001.txt"
    path.write_bytes(b"FINDINGS: caf\xe9 lungs are clear\n")

    with pytest.raises(DataFileError, match="UTF-8") as exc:
        readers.read_report(dirs.reports, "90000001", "70000001", TEST_HASH_KEY)
    assert "70000001" not in str(exc.value) and "90000001" not in str(exc.value)


def test_report_that_cannot_be_read_is_an_error_without_ids(dirs: DataDirs) -> None:
    path = dirs.reports / "files" / "p90" / "p90000001" / "s70000001.txt"
    path.unlink()
    path.mkdir()  # a directory where the report should be: an OSError holding the path

    with pytest.raises(DataFileError, match="cannot be read") as exc:
        readers.read_report(dirs.reports, "90000001", "70000001", TEST_HASH_KEY)
    assert "70000001" not in str(exc.value) and "90000001" not in str(exc.value)


# ---------------------------------------------------------------------------
# errors common to every CSV reader
# ---------------------------------------------------------------------------


READERS = {
    METADATA_FILE: lambda p: readers.read_metadata(p),
    SPLIT_FILE: lambda p: readers.read_split(p),
    CHEXPERT_FILE: lambda p: readers.read_chexpert(p, LABELS),
    STUDY_LIST_FILE: lambda p: readers.read_study_list(p),
}
NAMES = list(READERS)


@pytest.mark.parametrize("name", NAMES)
def test_missing_file_is_a_clear_error(tmp_path: Path, name: str) -> None:
    with pytest.raises(DataFileError, match=re.escape(name)):
        READERS[name](tmp_path / name)


@pytest.mark.parametrize("name", NAMES)
def test_file_that_is_not_gzip_is_a_clear_error(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_bytes(b"dicom_id,subject_id\n")

    with pytest.raises(DataFileError, match=re.escape(name)):
        READERS[name](path)


@pytest.mark.parametrize("name", NAMES)
def test_empty_file_is_a_clear_error(tmp_path: Path, name: str) -> None:
    with pytest.raises(DataFileError, match="header"):
        READERS[name](write_gz(tmp_path / name, ""))


@pytest.mark.parametrize("name", NAMES)
def test_missing_columns_are_named(tmp_path: Path, name: str) -> None:
    header, *rows = _plain(name).splitlines()
    kept = ",".join(c for c in header.split(",") if c != "subject_id")
    path = write_gz(tmp_path / name, "\n".join([kept, *rows]) + "\n")

    with pytest.raises(DataFileError, match=r"missing columns.*subject_id"):
        READERS[name](path)


@pytest.mark.parametrize("name", NAMES)
def test_row_with_a_field_too_few_is_malformed(tmp_path: Path, name: str) -> None:
    header, first, *_ = _plain(name).splitlines()
    path = write_gz(tmp_path / name, f"{header}\n{first.rsplit(',', 1)[0]}\n")

    with pytest.raises(DataFileError, match=r"line 2.*fields"):
        READERS[name](path)


@pytest.mark.parametrize("name", NAMES)
def test_row_with_a_field_too_many_is_malformed(tmp_path: Path, name: str) -> None:
    header, first, *_ = _plain(name).splitlines()
    path = write_gz(tmp_path / name, f"{header}\n{first},extra\n")

    with pytest.raises(DataFileError, match=r"line 2.*fields"):
        READERS[name](path)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("bad", ["p90000001", "", "12a", "1.5e7"])
def test_subject_id_that_is_not_digits_is_rejected_without_its_value(
    tmp_path: Path, name: str, bad: str
) -> None:
    header, first, *_ = _plain(name).splitlines()
    columns = header.split(",")
    cells = first.split(",")
    cells[columns.index("subject_id")] = bad
    path = write_gz(tmp_path / name, f"{header}\n{','.join(cells)}\n")

    with pytest.raises(DataFileError, match=r"line 2.*'subject_id'") as exc:
        READERS[name](path)
    if bad:
        assert bad not in str(exc.value)


@pytest.mark.parametrize("name", [METADATA_FILE, SPLIT_FILE])
@pytest.mark.parametrize("bad", ["", "../../secret", "a b"])
def test_dicom_id_unsafe_in_a_path_is_rejected(tmp_path: Path, name: str, bad: str) -> None:
    header, first, *_ = _plain(name).splitlines()
    cells = first.split(",")
    cells[0] = bad
    path = write_gz(tmp_path / name, f"{header}\n{','.join(cells)}\n")

    with pytest.raises(DataFileError, match=r"line 2.*'dicom_id'"):
        READERS[name](path)
