"""The reference Findings export (decision 0015; decision 0014 amendment): for the studies of one
split manifest, each report's Findings section, read and extracted through the data module, in
a report file keyed by study hash. The M0 pipeline itself still writes no text."""

import csv
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from chestxpg.data import DataFileError, hashing, pipeline
from chestxpg.data.findings import extract_findings
from chestxpg.data.outputs import MANIFEST_COLUMNS
from chestxpg.data.readers import read_report
from chestxpg.data.references import export_references, read_manifest
from chestxpg.data.report_files import REFERENCE_LABEL, ReportKind, read_report_file
from chestxpg.vocab import load_vocabulary
from tests.conftest import SPEC_VOCAB_PATH
from tests.fakes.mimic import DataDirs, install_fixture

KEY = hashing.TEST_HASH_KEY
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> tuple[DataDirs, Path]:
    root = tmp_path_factory.mktemp("references")
    dirs = install_fixture(root / "data")
    out = root / "manifests"
    pipeline.prepare(
        dirs.jpg, dirs.reports, out, VOCAB, seed=7, hash_key=KEY, pilot_size=2, confirm_size=2
    )
    return dirs, out


def _rows(manifest: Path) -> list[dict[str, str]]:
    with manifest.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_the_manifest_is_read_with_its_hashes_and_ids(prepared: tuple[DataDirs, Path]) -> None:
    _, out = prepared
    manifest = out / "manifest_test.csv"

    rows = read_manifest(manifest)

    assert [(r.study_hash, r.subject_id, r.study_id) for r in rows] == [
        (r["study_hash"], r["subject_id"], r["study_id"]) for r in _rows(manifest)
    ]


def test_the_manifest_gives_each_study_s_image(prepared: tuple[DataDirs, Path]) -> None:
    """The P0 runner (decision 0018) reads the image path relative to the JPG directory."""
    _, out = prepared
    manifest = out / "manifest_pilot.csv"

    rows = read_manifest(manifest)

    assert [(r.dicom_id, r.image_path) for r in rows] == [
        (r["dicom_id"], r["image_path"]) for r in _rows(manifest)
    ]
    for r in rows:
        expected = f"files/p{r.subject_id[:2]}/p{r.subject_id}/s{r.study_id}/{r.dicom_id}.jpg"
        assert r.image_path == expected


def test_each_study_s_findings_are_exported_by_hash(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    manifest = out / "manifest_test.csv"
    target = tmp_path / "reference.jsonl"

    exported = export_references(manifest, dirs.reports, target, KEY)

    read = read_report_file(target, "reference")
    rows = read_manifest(manifest)
    assert exported.studies == len(rows) == read.header.studies
    for row in rows:
        report = read_report(dirs.reports, row.subject_id, row.study_id, KEY)
        assert report is not None
        assert read.texts[row.study_hash] == extract_findings(report.text).text
    assert exported.output_sha256 == hashlib.sha256(target.read_bytes()).hexdigest()


def test_the_header_names_the_manifest_and_is_not_machine_generated(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    manifest = out / "manifest_pilot.csv"
    target = tmp_path / "reference.jsonl"
    export_references(manifest, dirs.reports, target, KEY)

    header = read_report_file(target, "reference").header

    assert (header.kind, header.label, header.machine_generated) == (
        ReportKind.REFERENCE,
        REFERENCE_LABEL,
        False,
    )
    assert header.source["manifest"] == "manifest_pilot.csv"
    assert header.source["manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert header.source["study_hash"] == "hmac-sha256"


def test_the_file_holds_no_dataset_ids(prepared: tuple[DataDirs, Path], tmp_path: Path) -> None:
    dirs, out = prepared
    manifest = out / "manifest_test.csv"
    target = tmp_path / "reference.jsonl"
    export_references(manifest, dirs.reports, target, KEY)

    text = target.read_text(encoding="utf-8")

    for row in read_manifest(manifest):
        assert row.study_id not in text and row.subject_id not in text


def test_another_key_is_refused_before_any_report_is_read(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    target = tmp_path / "reference.jsonl"

    with pytest.raises(DataFileError, match="does not match the key"):
        export_references(out / "manifest_test.csv", dirs.reports, target, b"another-key")
    assert not target.exists()


def test_a_missing_report_is_named_by_its_study_hash(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    manifest = out / "manifest_test.csv"
    (row, *_) = read_manifest(manifest)
    reports = tmp_path / "reports"
    shutil.copytree(dirs.reports, reports)
    (reports / _rows(manifest)[0]["report_path"]).unlink()

    with pytest.raises(DataFileError, match=row.study_hash) as caught:
        export_references(manifest, reports, tmp_path / "reference.jsonl", KEY)

    assert row.study_id not in str(caught.value)


def test_an_existing_output_is_never_overwritten(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    target = tmp_path / "reference.jsonl"
    target.write_text("earlier", encoding="utf-8")

    with pytest.raises(DataFileError, match="already exists"):
        export_references(out / "manifest_test.csv", dirs.reports, target, KEY)
    assert target.read_text(encoding="utf-8") == "earlier"


def _write_manifest(path: Path, header: tuple[str, ...], rows: list[list[str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    return path


GOOD = [
    "1",
    hashing.study_hash("70000001", KEY),
    "90000001",
    "70000001",
    "d1",
    "files/p90/p90000001/s70000001/d1.jpg",
    "files/p90/p90000001/s70000001.txt",
    "normal",
    "test",
]


@pytest.mark.parametrize(
    ("header", "rows", "message"),
    [
        (MANIFEST_COLUMNS[:-1], [GOOD[:-1]], "columns"),
        (MANIFEST_COLUMNS, [], "no studies"),
        (MANIFEST_COLUMNS, [GOOD, GOOD], "line 3"),
        (MANIFEST_COLUMNS, [[*GOOD[:1], "ab", *GOOD[2:]]], "study_hash"),
        (MANIFEST_COLUMNS, [[*GOOD[:2], "9x", *GOOD[3:]]], "subject_id"),
        (MANIFEST_COLUMNS, [[*GOOD[:6], "files/elsewhere.txt", *GOOD[7:]]], "report_path"),
        (MANIFEST_COLUMNS, [[*GOOD[:5], "files/elsewhere.jpg", *GOOD[6:]]], "image_path"),
    ],
)
def test_a_malformed_manifest_is_refused_by_line(
    tmp_path: Path, header: tuple[str, ...], rows: list[list[str]], message: str
) -> None:
    manifest = _write_manifest(tmp_path / "manifest_test.csv", header, rows)

    with pytest.raises(DataFileError, match=message) as caught:
        read_manifest(manifest)

    assert "70000001" not in str(caught.value)


def test_the_export_metadata_is_json_serialisable(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    exported = export_references(out / "manifest_test.csv", dirs.reports, tmp_path / "r.jsonl", KEY)

    assert json.loads(json.dumps(exported.__dict__))["studies"] == exported.studies


# --limit (P0 runs the first N studies of a manifest; decision 0015, amendment 2026-11-20)


def test_a_limit_exports_the_first_studies_in_manifest_order(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    manifest = out / "manifest_test.csv"
    rows = read_manifest(manifest)
    assert len(rows) >= 2  # the fixture gives a limit something to cut
    target = tmp_path / "reference.jsonl"

    exported = export_references(manifest, dirs.reports, target, KEY, limit=1)

    read = read_report_file(target, "reference")
    assert set(read.texts) == {rows[0].study_hash}  # the run_pilot.py --limit selection
    assert exported.studies == read.header.studies == 1


def test_a_limited_export_names_the_whole_manifest_and_the_limit(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    manifest = out / "manifest_test.csv"
    target = tmp_path / "reference.jsonl"
    export_references(manifest, dirs.reports, target, KEY, limit=1)

    source = read_report_file(target, "reference").header.source

    assert source["manifest"] == "manifest_test.csv"
    assert source["manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert source["first"] == 1


def test_without_a_limit_the_header_names_none_and_the_bytes_are_unchanged(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    manifest = out / "manifest_test.csv"
    plain, limited = tmp_path / "plain.jsonl", tmp_path / "all.jsonl"
    export_references(manifest, dirs.reports, plain, KEY)
    export_references(manifest, dirs.reports, limited, KEY, limit=None)

    assert "first" not in read_report_file(plain, "reference").header.source
    assert plain.read_bytes() == limited.read_bytes()


def test_a_limit_above_the_manifest_size_exports_every_study(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    manifest = out / "manifest_test.csv"
    target = tmp_path / "reference.jsonl"

    exported = export_references(manifest, dirs.reports, target, KEY, limit=10_000)

    assert exported.studies == len(read_manifest(manifest))


def test_every_row_s_hash_is_checked_even_beyond_the_limit(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    rows = _rows(out / "manifest_test.csv")
    rows[-1]["study_hash"] = "0" * 64
    manifest = _write_manifest(
        tmp_path / "manifest_test.csv", MANIFEST_COLUMNS, [list(r.values()) for r in rows]
    )
    target = tmp_path / "reference.jsonl"

    with pytest.raises(DataFileError, match=f"line {len(rows) + 1}: the study hash"):
        export_references(manifest, dirs.reports, target, KEY, limit=1)
    assert not target.exists()


@pytest.mark.parametrize("limit", [0, -1])
def test_a_limit_below_one_is_refused(
    prepared: tuple[DataDirs, Path], tmp_path: Path, limit: int
) -> None:
    dirs, out = prepared
    target = tmp_path / "reference.jsonl"

    with pytest.raises(ValueError, match="at least 1"):
        export_references(out / "manifest_test.csv", dirs.reports, target, KEY, limit=limit)
    assert not target.exists()


# --offset (task 3d C2): the manifest's studies N+1 ... N+limit, as run_pilot.py --offset N


@pytest.mark.xfail(strict=True, reason="export_references has no offset yet")
def test_an_offset_skips_the_first_studies_and_is_named_in_the_header(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    manifest = out / "manifest_test.csv"
    rows = read_manifest(manifest)
    target = tmp_path / "reference.jsonl"

    exported = export_references(manifest, dirs.reports, target, KEY, offset=1, limit=1)

    read = read_report_file(target, "reference")
    assert set(read.texts) == {rows[1].study_hash}
    assert exported.studies == 1
    assert (read.header.source["offset"], read.header.source["first"]) == (1, 1)


@pytest.mark.xfail(strict=True, reason="export_references has no offset yet")
def test_an_offset_of_zero_is_named_but_selects_the_same_studies(
    prepared: tuple[DataDirs, Path], tmp_path: Path
) -> None:
    dirs, out = prepared
    manifest = out / "manifest_test.csv"
    plain, zero = tmp_path / "plain.jsonl", tmp_path / "zero.jsonl"
    export_references(manifest, dirs.reports, plain, KEY, limit=1)
    export_references(manifest, dirs.reports, zero, KEY, offset=0, limit=1)

    assert read_report_file(plain, "reference").texts == read_report_file(zero, "reference").texts
    assert "offset" not in read_report_file(plain, "reference").header.source


@pytest.mark.xfail(strict=True, reason="export_references has no offset yet")
@pytest.mark.parametrize("offset", [-1, 10_000])
def test_an_offset_below_zero_or_past_the_manifest_is_refused(
    prepared: tuple[DataDirs, Path], tmp_path: Path, offset: int
) -> None:
    dirs, out = prepared
    target = tmp_path / "reference.jsonl"

    with pytest.raises((ValueError, DataFileError), match="offset"):
        export_references(out / "manifest_test.csv", dirs.reports, target, KEY, offset=offset)
    assert not target.exists()
