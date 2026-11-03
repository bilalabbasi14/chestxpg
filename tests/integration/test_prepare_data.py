"""The M0 pipeline end to end on synthetic data (spec v0.7 §8, §12.3, §12.4; decision 0014):
scripts/prepare_data.py and `chestxpg.data.prepare`. Every data directory is generated under
pytest's temporary directory; the data-directory and key variables are cleared for every test."""

import csv
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data import errors, hashing, outputs, pipeline, strata
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.mimic import (
    CHEXPERT_FILE,
    METADATA_FILE,
    SENTINEL,
    SPLIT_FILE,
    STUDY_LIST_FILE,
    DataDirs,
    install_fixture,
    write_cohort,
    write_gz,
)

pytestmark = pytest.mark.integrity

SEED = 20261104
JPG_VARIABLE = "CHESTXPG_JPG_DIR"
REPORTS_VARIABLE = "CHESTXPG_REPORTS_DIR"
KEY_VARIABLE = "CHESTXPG_HASH_KEY"
RUN_KEY = "synthetic-run-key"  # for the script, which refuses the documented test key
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
RAW_IDS = ("90000001", "70000001", "042c1d81")  # a subject, a study, a dicom_id's start


@pytest.fixture(autouse=True)
def _no_data_location_or_key_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(JPG_VARIABLE, raising=False)
    monkeypatch.delenv(REPORTS_VARIABLE, raising=False)
    monkeypatch.delenv(KEY_VARIABLE, raising=False)


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "prepare_data", REPO_ROOT / "scripts" / "prepare_data.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _isolated_main(tmp_path: Path, *args: str) -> int:
    """The script with its repository root in the temporary directory, so that it cannot read a
    real key file on this machine."""
    script = _script()
    script.REPO_ROOT = tmp_path / "repo"
    code: int = script.main(list(args))
    return code


@pytest.fixture
def run_key(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv(KEY_VARIABLE, RUN_KEY)
    return RUN_KEY


def _prepare(dirs: DataDirs, out: Path, vocabulary: Vocabulary = VOCAB, **kw: Any) -> Any:
    options: dict[str, Any] = {
        "seed": SEED,
        "hash_key": hashing.TEST_HASH_KEY,
        "pilot_size": 2,
        "confirm_size": 2,
        **kw,
    }
    return pipeline.prepare(dirs.jpg, dirs.reports, out, vocabulary, **options)


def _args(dirs: DataDirs, out: Path) -> tuple[str, ...]:
    return (
        "--jpg-dir",
        str(dirs.jpg),
        "--reports-dir",
        str(dirs.reports),
        "--out",
        str(out),
        "--seed",
        "1",
        "--pilot-size",
        "2",
        "--confirm-size",
        "2",
    )


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture
def dirs(tmp_path: Path) -> DataDirs:
    return install_fixture(tmp_path / "data")


@pytest.fixture
def prepared(dirs: DataDirs, tmp_path: Path) -> Path:
    out = tmp_path / "out"
    _prepare(dirs, out)
    return out


# ---------------------------------------------------------------------------
# the inclusion flow
# ---------------------------------------------------------------------------


def _flow(out: Path) -> dict[str, dict[str, str]]:
    return {row["step"]: row for row in _rows(out / outputs.FLOW_FILE)}


def test_flow_counts_every_reason_once(prepared: Path) -> None:
    """Each synthetic study in `tests/fixtures/mimic/build_fixtures.py` removed at one step."""
    flow = _flow(prepared)

    assert flow["start"]["remaining"] == "25"
    for step in (
        "no_frontal_image",
        "no_official_split",
        "not_in_study_list",
        "report_missing",
        "no_findings_section",
        "combined_findings_header",
        "findings_only_placeholders",
        "findings_too_short",
        "no_strata_label",
        "subject_also_in_official_test",
        "extra_study_test_patient",
    ):
        assert flow[step]["removed"] == "1", step


def test_flow_arithmetic_matches_the_manifests(prepared: Path) -> None:
    rows = _rows(prepared / outputs.FLOW_FILE)
    start = int(rows[0]["remaining"])
    removed = sum(int(r["removed"]) for r in rows)
    in_manifests = sum(len(_rows(prepared / name)) for name in outputs.MANIFEST_FILES.values())

    assert start - removed == int(rows[-1]["remaining"]) == in_manifests


def test_flow_rows_give_a_reason_and_no_ids(prepared: Path) -> None:
    text = (prepared / outputs.FLOW_FILE).read_text(encoding="utf-8")

    assert all(row["reason"] for row in _rows(prepared / outputs.FLOW_FILE))
    assert not any(raw in text for raw in RAW_IDS)


# ---------------------------------------------------------------------------
# manifests
# ---------------------------------------------------------------------------


def _manifest(out: Path, split: str) -> list[dict[str, str]]:
    return _rows(out / outputs.MANIFEST_FILES[split])


def _all_rows(out: Path) -> list[dict[str, str]]:
    return [row for split in outputs.MANIFEST_FILES for row in _manifest(out, split)]


def test_manifests_hold_the_hash_the_ids_the_path_and_the_stratum(prepared: Path) -> None:
    for row in _all_rows(prepared):
        assert row["study_hash"] == hashing.study_hash(row["study_id"], hashing.TEST_HASH_KEY)
        assert row["image_path"] == (
            f"files/p{row['subject_id'][:2]}/p{row['subject_id']}/"
            f"s{row['study_id']}/{row['dicom_id']}.jpg"
        )
        assert row["stratum"] in {"normal", "abnormal"}


def test_manifests_choose_the_frontal_image_of_the_fixture(prepared: Path) -> None:
    """70000001 has a lateral, an AP and a PA image: the PA, its third. 70000002 has two AP
    images: the first. One of the two may be dropped as the patient's extra study."""
    chosen = {r["study_id"]: r["dicom_id"].split("-")[1] for r in _all_rows(prepared)}

    assert {"70000001", "70000002"} & set(chosen)
    assert chosen.get("70000001", "00000003") == "00000003"
    assert chosen.get("70000002", "00000001") == "00000001"


def test_no_subject_is_in_two_manifests(prepared: Path) -> None:
    seen: dict[str, str] = {}
    for split in outputs.MANIFEST_FILES:
        for row in _manifest(prepared, split):
            assert seen.setdefault(row["subject_id"], split) == split


def test_the_overlapping_subject_stays_only_in_test(prepared: Path) -> None:
    by_subject = {
        split: {r["subject_id"] for r in _manifest(prepared, split)}
        for split in outputs.MANIFEST_FILES
    }

    assert "90000022" in by_subject["test"]
    assert not any("90000022" in by_subject[s] for s in ("pilot", "confirm", "pool"))


def test_strata_in_the_manifests_follow_the_label_file(prepared: Path) -> None:
    stratum = {r["study_id"]: r["stratum"] for r in _all_rows(prepared)}

    assert stratum["70000003"] == "normal"  # all blank
    assert stratum["70000004"] == "normal"  # Support Devices only
    assert stratum["70000005"] == "abnormal"  # uncertain Pneumonia
    assert stratum["70000006"] == "normal"  # negative


def test_the_strata_source_can_be_replaced(dirs: DataDirs, tmp_path: Path) -> None:
    class AllAbnormal:
        name = "all-abnormal"

        def stratum(self, study_id: str) -> Any:
            return strata.Stratum.ABNORMAL

    out = tmp_path / "out"
    _prepare(dirs, out, strata=AllAbnormal())

    assert {r["stratum"] for r in _all_rows(out)} == {"abnormal"}
    metadata = json.loads((out / outputs.METADATA_FILE).read_text(encoding="utf-8"))
    assert metadata["strata_source"] == "all-abnormal"
    assert _flow(out)["no_strata_label"]["removed"] == "0"


# ---------------------------------------------------------------------------
# metadata and download lists
# ---------------------------------------------------------------------------


def _metadata(out: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((out / outputs.METADATA_FILE).read_text(encoding="utf-8"))
    return data


def test_metadata_records_seed_inputs_counts_and_output_hashes(
    prepared: Path, dirs: DataDirs
) -> None:
    metadata = _metadata(prepared)

    assert metadata["seed"] == SEED
    assert metadata["strata_source"] == "chexpert-file"
    assert metadata["vocabulary_sha256"] == VOCAB.sha256
    assert metadata["input_files"] == {
        **{
            n: hashing.file_sha256(dirs.jpg / n) for n in (METADATA_FILE, SPLIT_FILE, CHEXPERT_FILE)
        },
        STUDY_LIST_FILE: hashing.file_sha256(dirs.reports / STUDY_LIST_FILE),
    }
    for name, digest in metadata["outputs"].items():
        assert hashing.file_sha256(prepared / name) == digest
    assert set(outputs.MANIFEST_FILES.values()) <= set(metadata["outputs"])
    for split, name in outputs.MANIFEST_FILES.items():
        rows = _rows(prepared / name)
        counts = metadata["counts"][split]
        assert counts["studies"] == len(rows)
        assert counts["patients"] == len({r["subject_id"] for r in rows})
        assert counts["normal"] + counts["abnormal"] == len(rows)


def test_metadata_reports_the_official_split_overlap(prepared: Path) -> None:
    assert _metadata(prepared)["official_test_overlap_subjects"] == 1


def test_metadata_pins_the_reports_read(prepared: Path, dirs: DataDirs, tmp_path: Path) -> None:
    before = _metadata(prepared)["reports"]
    assert before["read"] == 21 and len(before["digest"]) == 64

    report = dirs.reports / "files" / "p90" / "p90000002" / "s70000003.txt"
    report.write_bytes(report.read_bytes() + b" An edit.\n")
    other = tmp_path / "other"
    _prepare(dirs, other)

    assert _metadata(other)["reports"]["digest"] != before["digest"]


def test_download_lists_hold_the_relative_image_paths(prepared: Path) -> None:
    selected = (prepared / outputs.IMAGE_LIST_FILE).read_bytes().decode("utf-8")
    pool = (prepared / outputs.POOL_IMAGE_LIST_FILE).read_bytes().decode("utf-8")

    assert "\r" not in selected and selected.endswith("\n")
    assert selected.splitlines() == [
        r["image_path"]
        for split in ("pilot", "confirm", "test")
        for r in _manifest(prepared, split)
    ]
    assert pool.splitlines() == [r["image_path"] for r in _manifest(prepared, "pool")]
    assert all(p.startswith("files/p") and p.endswith(".jpg") for p in selected.splitlines())


def test_test_list_order_is_the_manifest_order(prepared: Path) -> None:
    rows = _manifest(prepared, "test")

    assert [int(r["position"]) for r in rows] == list(range(1, len(rows) + 1))


# ---------------------------------------------------------------------------
# no report text anywhere
# ---------------------------------------------------------------------------


def test_outputs_contain_no_report_text(prepared: Path) -> None:
    written = [p for p in prepared.rglob("*") if p.is_file()]

    assert len(written) == 8
    for path in written:
        data = path.read_bytes()
        assert SENTINEL.encode() not in data, path
        assert b"lungs are clear" not in data, path


def test_script_prints_only_counts_and_hashes(
    dirs: DataDirs, tmp_path: Path, run_key: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _isolated_main(tmp_path, *_args(dirs, tmp_path / "out"))
    printed = capsys.readouterr()
    text = printed.out + printed.err

    assert code == 0
    assert SENTINEL not in text and "lungs" not in text
    assert not re.search(r"\b[79]000\d{4}\b", text)  # the fixture's raw subject and study IDs
    assert hashing.file_sha256(dirs.jpg / METADATA_FILE) in text
    assert str(dirs.jpg) not in text and str(dirs.reports) not in text


# ---------------------------------------------------------------------------
# data location, seed and existing outputs
# ---------------------------------------------------------------------------


def test_the_seed_is_required(dirs: DataDirs, tmp_path: Path, run_key: str) -> None:
    with pytest.raises(SystemExit):
        _isolated_main(
            tmp_path,
            "--jpg-dir",
            str(dirs.jpg),
            "--reports-dir",
            str(dirs.reports),
            "--out",
            str(tmp_path / "out"),
        )


def test_a_data_file_error_is_reported_without_a_value(
    tmp_path: Path, run_key: str, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "data"
    write_gz(
        data / METADATA_FILE,
        "dicom_id,subject_id,study_id,ViewPosition\nabc-1,p7654321,70000001,PA\n",
    )

    args = ("--jpg-dir", str(data), "--reports-dir", str(data), "--out", str(tmp_path / "o"))
    args = (*args, "--seed", "1")
    assert _isolated_main(tmp_path, *args) == 1
    err = capsys.readouterr().err
    assert METADATA_FILE in err and "line 2" in err and "7654321" not in err


def test_existing_outputs_are_never_overwritten(dirs: DataDirs, prepared: Path) -> None:
    """A second run could silently replace the split behind a hashed manifest (§12.4)."""
    before = (prepared / outputs.METADATA_FILE).read_bytes()

    with pytest.raises(errors.DataFileError, match="already"):
        _prepare(dirs, prepared, seed=SEED + 1)
    assert (prepared / outputs.METADATA_FILE).read_bytes() == before


def test_the_same_seed_gives_identical_files(dirs: DataDirs, tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    _prepare(dirs, first)
    _prepare(dirs, second)

    names = sorted(p.name for p in first.iterdir())
    assert names == sorted(p.name for p in second.iterdir())
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


def test_another_seed_changes_the_manifests(tmp_path: Path) -> None:
    data = write_cohort(tmp_path / "data", dev_patients=60, test_patients=20)
    first, second = tmp_path / "first", tmp_path / "second"
    _prepare(data, first, pilot_size=10, confirm_size=10, seed=1)
    _prepare(data, second, pilot_size=10, confirm_size=10, seed=2)

    assert (first / outputs.MANIFEST_FILES["pilot"]).read_bytes() != (
        second / outputs.MANIFEST_FILES["pilot"]
    ).read_bytes()


# ---------------------------------------------------------------------------
# consistency across files, and the default sizes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "text"),
    [
        (SPLIT_FILE, "dicom_id,study_id,subject_id,split\nabc-1,70000001,90000099,train\n"),
        (
            STUDY_LIST_FILE,
            "subject_id,study_id,path\n90000099,70000001,files/p90/p90000099/s70000001.txt\n",
        ),
    ],
)
def test_a_subject_that_disagrees_across_files_is_an_error(
    tmp_path: Path, name: str, text: str
) -> None:
    data = write_cohort(tmp_path / "data", dev_patients=10, test_patients=4)
    write_gz((data.reports if name == STUDY_LIST_FILE else data.jpg) / name, text)

    with pytest.raises(errors.DataFileError, match="subject"):
        _prepare(data, tmp_path / "out")


def test_default_sizes_on_a_generated_cohort(tmp_path: Path) -> None:
    data = write_cohort(tmp_path / "data", dev_patients=420, test_patients=30)
    out = tmp_path / "out"

    prepared = pipeline.prepare(
        data.jpg, data.reports, out, VOCAB, seed=SEED, hash_key=hashing.TEST_HASH_KEY
    )

    assert prepared.counts["pilot"]["studies"] == 150
    assert prepared.counts["confirm"]["studies"] == 200
    assert prepared.counts["test"]["patients"] == 30
    assert prepared.counts["pool"]["patients"] == 420 - 350


# ---------------------------------------------------------------------------
# the keyed study hash
# ---------------------------------------------------------------------------


def _keyed(dirs: DataDirs, out: Path, key: bytes) -> list[dict[str, str]]:
    _prepare(dirs, out, hash_key=key)
    return _all_rows(out)


def test_manifests_hold_the_keyed_hash(dirs: DataDirs, tmp_path: Path) -> None:
    for row in _keyed(dirs, tmp_path / "out", b"one key"):
        assert row["study_hash"] == hashing.study_hash(row["study_id"], b"one key")


def test_the_key_changes_only_the_hash_column(dirs: DataDirs, tmp_path: Path) -> None:
    """The splits, their order and every other column depend on the seed, not on the key."""
    first = _keyed(dirs, tmp_path / "first", b"one key")
    second = _keyed(dirs, tmp_path / "second", b"another key")

    assert [{**r, "study_hash": ""} for r in first] == [{**r, "study_hash": ""} for r in second]
    assert all(a["study_hash"] != b["study_hash"] for a, b in zip(first, second, strict=True))


def test_the_key_reaches_no_output(dirs: DataDirs, tmp_path: Path) -> None:
    _keyed(dirs, tmp_path / "out", b"a-very-particular-key")

    for path in (tmp_path / "out").iterdir():
        assert b"a-very-particular-key" not in path.read_bytes(), path


def test_metadata_names_the_hash_scheme_and_not_the_key(dirs: DataDirs, tmp_path: Path) -> None:
    _keyed(dirs, tmp_path / "out", b"one key")

    assert _metadata(tmp_path / "out")["study_hash"] == "hmac-sha256"


def test_script_without_a_key_stops_before_writing(
    dirs: DataDirs, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"

    assert _isolated_main(tmp_path, *_args(dirs, out)) == 2
    assert KEY_VARIABLE in capsys.readouterr().err
    assert not out.exists()


def test_script_refuses_the_documented_test_key(
    dirs: DataDirs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY_VARIABLE, hashing.TEST_HASH_KEY.decode())
    out = tmp_path / "out"

    assert _isolated_main(tmp_path, *_args(dirs, out)) == 2
    assert not out.exists()


def test_script_hashes_with_the_key_from_the_environment_and_never_prints_it(
    dirs: DataDirs, tmp_path: Path, run_key: str, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"

    assert _isolated_main(tmp_path, *_args(dirs, out)) == 0
    printed = capsys.readouterr()
    assert RUN_KEY not in printed.out + printed.err
    for row in _all_rows(out):
        assert row["study_hash"] == hashing.study_hash(row["study_id"], RUN_KEY.encode())


def test_script_reads_the_key_from_the_git_ignored_file(dirs: DataDirs, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / hashing.HASH_KEY_FILE).write_text(f"{RUN_KEY}\n", encoding="utf-8")
    out = tmp_path / "out"

    assert _isolated_main(tmp_path, *_args(dirs, out)) == 0
    for row in _all_rows(out):
        assert row["study_hash"] == hashing.study_hash(row["study_id"], RUN_KEY.encode())


# ---------------------------------------------------------------------------
# two data directories
# ---------------------------------------------------------------------------


def _trees(tmp_path: Path) -> tuple[Path, Path]:
    made = install_fixture(tmp_path)
    return made.jpg, made.reports


def _sizes() -> tuple[str, ...]:
    return ("--seed", "1", "--pilot-size", "2", "--confirm-size", "2")


def test_prepare_reads_each_file_from_its_own_directory(tmp_path: Path) -> None:
    jpg, reports = _trees(tmp_path)
    out = tmp_path / "out"

    pipeline.prepare(
        jpg,
        reports,
        out,
        VOCAB,
        seed=SEED,
        hash_key=hashing.TEST_HASH_KEY,
        pilot_size=2,
        confirm_size=2,
    )

    assert _flow(out)["start"]["remaining"] == "25"
    assert _metadata(out)["input_files"] == {
        **{n: hashing.file_sha256(jpg / n) for n in (METADATA_FILE, SPLIT_FILE, CHEXPERT_FILE)},
        STUDY_LIST_FILE: hashing.file_sha256(reports / STUDY_LIST_FILE),
    }


@pytest.mark.parametrize(
    ("name", "wrong_side"),
    [
        (METADATA_FILE, "mimic-cxr"),
        (SPLIT_FILE, "mimic-cxr"),
        (CHEXPERT_FILE, "mimic-cxr"),
        (STUDY_LIST_FILE, "mimic-cxr-jpg"),
    ],
)
def test_a_file_in_the_other_directory_is_not_found(
    tmp_path: Path, name: str, wrong_side: str
) -> None:
    jpg, reports = _trees(tmp_path)
    right = jpg if wrong_side == "mimic-cxr" else reports
    (right / name).rename(tmp_path / wrong_side / name)

    with pytest.raises(errors.DataFileError, match=re.escape(name)):
        pipeline.prepare(
            jpg,
            reports,
            tmp_path / "out",
            VOCAB,
            seed=SEED,
            hash_key=hashing.TEST_HASH_KEY,
            pilot_size=2,
            confirm_size=2,
        )


def test_script_takes_both_directories_as_arguments(tmp_path: Path, run_key: str) -> None:
    jpg, reports = _trees(tmp_path)
    args = ("--jpg-dir", str(jpg), "--reports-dir", str(reports), "--out", str(tmp_path / "out"))

    assert _isolated_main(tmp_path, *args, *_sizes()) == 0
    assert (tmp_path / "out" / outputs.METADATA_FILE).is_file()


def test_script_takes_both_directories_from_the_environment(
    tmp_path: Path, run_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    jpg, reports = _trees(tmp_path)
    monkeypatch.setenv(JPG_VARIABLE, str(jpg))
    monkeypatch.setenv(REPORTS_VARIABLE, str(reports))

    assert _isolated_main(tmp_path, "--out", str(tmp_path / "out"), *_sizes()) == 0


def test_each_argument_wins_over_its_variable(
    tmp_path: Path, run_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    jpg, reports = _trees(tmp_path)
    monkeypatch.setenv(JPG_VARIABLE, str(tmp_path / "nowhere"))
    monkeypatch.setenv(REPORTS_VARIABLE, str(tmp_path / "nowhere"))
    args = ("--jpg-dir", str(jpg), "--reports-dir", str(reports), "--out", str(tmp_path / "out"))

    assert _isolated_main(tmp_path, *args, *_sizes()) == 0


@pytest.mark.parametrize(
    ("given", "missing_flag", "missing_variable"),
    [
        ("--jpg-dir", "--reports-dir", REPORTS_VARIABLE),
        ("--reports-dir", "--jpg-dir", JPG_VARIABLE),
    ],
)
def test_a_missing_directory_stops_the_script_and_is_named(
    tmp_path: Path,
    run_key: str,
    capsys: pytest.CaptureFixture[str],
    given: str,
    missing_flag: str,
    missing_variable: str,
) -> None:
    out = tmp_path / "out"

    assert _isolated_main(tmp_path, given, str(tmp_path), "--out", str(out), *_sizes()) == 2
    err = capsys.readouterr().err
    assert missing_flag in err and missing_variable in err
    assert not out.exists()


def test_the_single_data_directory_is_gone(tmp_path: Path, run_key: str) -> None:
    with pytest.raises(SystemExit):
        _isolated_main(
            tmp_path, "--data-dir", str(tmp_path), "--out", str(tmp_path / "o"), *_sizes()
        )


# ---------------------------------------------------------------------------
# the output directory stays outside the repository
# ---------------------------------------------------------------------------

INSIDE = "the script does not check where the output directory is"


def _repo(tmp_path: Path) -> Path:
    """The stand-in repository `_isolated_main` gives the script."""
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo


@pytest.mark.xfail(strict=True, reason=INSIDE)
@pytest.mark.parametrize("inside", [".", "out", "a/b/out", "../repo/out", "a/../out"])
def test_script_refuses_an_output_directory_inside_the_repository(
    dirs: DataDirs,
    tmp_path: Path,
    run_key: str,
    capsys: pytest.CaptureFixture[str],
    inside: str,
) -> None:
    repo = _repo(tmp_path)
    out = repo / inside

    assert _isolated_main(tmp_path, *_args(dirs, out)) == 2
    err = capsys.readouterr().err
    assert "repository" in err
    assert str(tmp_path) not in err
    assert sorted(repo.iterdir()) == []


@pytest.mark.xfail(strict=True, reason=INSIDE)
def test_script_resolves_a_relative_output_directory_first(
    dirs: DataDirs, tmp_path: Path, run_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    monkeypatch.chdir(repo)

    assert _isolated_main(tmp_path, *_args(dirs, Path("out"))) == 2
    assert sorted(repo.iterdir()) == []


@pytest.mark.xfail(strict=True, reason=INSIDE)
def test_script_follows_a_link_into_the_repository(
    dirs: DataDirs, tmp_path: Path, run_key: str
) -> None:
    repo = _repo(tmp_path)
    link = tmp_path / "link"
    try:
        link.symlink_to(repo, target_is_directory=True)
    except OSError:
        pytest.skip("this machine cannot make symbolic links")

    assert _isolated_main(tmp_path, *_args(dirs, link / "out")) == 2
    assert sorted(repo.iterdir()) == []


@pytest.mark.xfail(strict=True, reason=INSIDE)
@pytest.mark.skipif(sys.platform != "win32", reason="only Windows paths ignore case")
def test_script_ignores_case_where_the_file_system_does(
    dirs: DataDirs, tmp_path: Path, run_key: str
) -> None:
    repo = _repo(tmp_path)

    assert _isolated_main(tmp_path, *_args(dirs, Path(str(repo).upper()) / "out")) == 2
    assert sorted(repo.iterdir()) == []


def test_script_allows_a_directory_beside_the_repository_with_a_similar_name(
    dirs: DataDirs, tmp_path: Path, run_key: str
) -> None:
    _repo(tmp_path)
    out = tmp_path / "repo-out"

    assert _isolated_main(tmp_path, *_args(dirs, out)) == 0
    assert (out / outputs.METADATA_FILE).is_file()


@pytest.mark.xfail(strict=True, reason=INSIDE)
def test_the_refusal_comes_before_the_key_and_the_data(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run that cannot write its outputs reads nothing, so this one has no key and no data."""
    repo = _repo(tmp_path)

    assert _isolated_main(tmp_path, "--out", str(repo / "out"), "--seed", "1") == 2
    err = capsys.readouterr().err
    assert "repository" in err
    assert "--jpg-dir" not in err and KEY_VARIABLE not in err


@pytest.mark.xfail(strict=True, reason=INSIDE)
def test_script_refuses_the_real_repository(tmp_path: Path, run_key: str) -> None:
    """The script's own root, not a stand-in. The data directories do not exist, so this test can
    write nothing to the repository whatever the script does."""
    out = REPO_ROOT / "zz_m0_out"
    none = str(tmp_path / "none")

    code = _script().main(
        ["--jpg-dir", none, "--reports-dir", none, "--out", str(out), "--seed", "1"]
    )

    assert code == 2
    assert not out.exists()
