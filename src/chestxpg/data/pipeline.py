"""The M0 data pipeline for MIMIC-CXR (spec v0.7 §8, §12.3, §12.4; decision 0014).

From the dataset's files to the split manifests: frontal filter, Findings, strata, splits, each
removal counted in the inclusion flow. It reads only `jpg_dir` and `reports_dir`, writes only
`out_dir` and logs nothing; what it returns holds counts and hashes, never IDs or report text.
"""

import hashlib
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chestxpg.data import layout, outputs
from chestxpg.data.errors import DataFileError
from chestxpg.data.findings import FindingsStatus, extract_findings
from chestxpg.data.flow import FlowRow, InclusionFlow
from chestxpg.data.hashing import file_sha256
from chestxpg.data.images import choose_frontal
from chestxpg.data.readers import (
    ImageRow,
    read_chexpert,
    read_metadata,
    read_report,
    read_split,
    read_study_list,
)
from chestxpg.data.splits import (
    CONFIRM_SIZE,
    OFFICIAL_TEST,
    PILOT_SIZE,
    Splits,
    Study,
    assign_splits,
    check_splits,
)
from chestxpg.data.strata import (
    CheXpertFileStrata,
    StrataSource,
    Stratum,
    chexpert_label_columns,
    pathology_labels,
)
from chestxpg.vocab.vocabulary import Vocabulary

DATASET_VERSIONS = {"mimic-cxr-jpg": "2.1.0", "mimic-cxr": "2.1.0"}
STUDY_HASH_SCHEME = "hmac-sha256"

_REPORT_STEPS = (
    (None, "report_missing", "no report file"),
    (FindingsStatus.NO_SECTION, "no_findings_section", "no Findings section"),
    (
        FindingsStatus.COMBINED_HEADER,
        "combined_findings_header",
        "Findings only under a header combining them with other content",
    ),
    (
        FindingsStatus.PLACEHOLDER_ONLY,
        "findings_only_placeholders",
        "Findings hold only de-identification tokens",
    ),
    (FindingsStatus.TOO_SHORT, "findings_too_short", "Findings under three words"),
)


@dataclass(frozen=True)
class Prepared:
    """What a run did, in counts and hashes."""

    flow: tuple[FlowRow, ...]
    counts: dict[str, dict[str, int]]  # per split: studies, patients, normal, abnormal
    official_test_overlap_subjects: int
    input_files: dict[str, str]
    reports_read: int
    reports_digest: str
    output_files: dict[str, str]
    metadata_sha256: str


def _check_subjects(rows: Iterable[Any], subject_of: Mapping[str, str], file_name: str) -> None:
    """A study another file also lists must have the metadata file's subject."""
    for row in rows:
        if subject_of.get(row.study_id, row.subject_id) != row.subject_id:
            raise DataFileError(
                f"{file_name}: a study's subject_id disagrees with {layout.METADATA_FILE}"
            )


def _counts(studies: tuple[Study, ...]) -> dict[str, int]:
    strata = Counter(s.stratum for s in studies)
    return {
        "studies": len(studies),
        "patients": len({s.subject_id for s in studies}),
        "normal": strata[Stratum.NORMAL],
        "abnormal": strata[Stratum.ABNORMAL],
    }


def _by_split(splits: Splits) -> dict[str, tuple[Study, ...]]:
    return {
        "pilot": splits.pilot,
        "confirm": splits.confirm,
        "test": splits.test,
        "pool": splits.pool,
    }


def prepare(
    jpg_dir: Path,
    reports_dir: Path,
    out_dir: Path,
    vocabulary: Vocabulary,
    *,
    seed: int,
    hash_key: bytes,
    pilot_size: int = PILOT_SIZE,
    confirm_size: int = CONFIRM_SIZE,
    strata: StrataSource | None = None,
) -> Prepared:
    """Run the pipeline. `hash_key` keys the study hashes and is never written. `strata` replaces
    the CheXpert-file source (the file is then not read).

    Raises `DataFileError` for unusable input or existing outputs, `DataIntegrityError` if an
    asserted invariant does not hold.
    """
    outputs.refuse_existing(out_dir)
    input_files: dict[str, str] = {}

    def source(directory: Path, name: str) -> Path:
        path = directory / name
        if not path.is_file():
            raise DataFileError(f"{name}: file not found")
        input_files[name] = file_sha256(path)
        return path

    images = read_metadata(source(jpg_dir, layout.METADATA_FILE))
    images_of: dict[str, list[ImageRow]] = defaultdict(list)
    for image in images:
        images_of[image.study_id].append(image)
    subject_of = {image.study_id: image.subject_id for image in images}
    flow = InclusionFlow(len(images_of), "studies in the metadata file")

    # 1. one frontal image per study
    chosen = {study: choose_frontal(rows) for study, rows in images_of.items()}
    kept = {study: image for study, image in chosen.items() if image is not None}
    flow.remove("no_frontal_image", "no image with ViewPosition PA or AP", len(chosen) - len(kept))

    # 2. the official split
    split_rows = read_split(source(jpg_dir, layout.SPLIT_FILE))
    _check_subjects(split_rows, subject_of, layout.SPLIT_FILE)
    official = {row.study_id: row.split for row in split_rows}
    before = len(kept)
    kept = {study: image for study, image in kept.items() if study in official}
    flow.remove("no_official_split", "no row in the split file", before - len(kept))

    # 3. the study list
    listed_rows = read_study_list(source(reports_dir, layout.STUDY_LIST_FILE))
    _check_subjects(listed_rows, subject_of, layout.STUDY_LIST_FILE)
    listed = {row.study_id for row in listed_rows}
    before = len(kept)
    kept = {study: image for study, image in kept.items() if study in listed}
    flow.remove("not_in_study_list", "no row in the study list", before - len(kept))

    # 4. Findings: the text is read here and goes no further
    outcome: dict[str, FindingsStatus | None] = {}
    digest = hashlib.sha256()
    reports_read = 0
    for study in sorted(kept):
        report = read_report(reports_dir, kept[study].subject_id, study, hash_key)
        if report is None:
            outcome[study] = None
            continue
        reports_read += 1
        digest.update(f"{study}\0{report.sha256}\n".encode())
        outcome[study] = extract_findings(report.text).status
    removed = Counter(outcome.values())
    for status, step, reason in _REPORT_STEPS:
        flow.remove(step, reason, removed[status])
    kept = {s: image for s, image in kept.items() if outcome[s] is FindingsStatus.OK}

    # 5. strata
    if strata is None:
        columns = sorted(chexpert_label_columns(vocabulary))
        label_rows = read_chexpert(source(jpg_dir, layout.CHEXPERT_FILE), columns)
        _check_subjects(label_rows, subject_of, layout.CHEXPERT_FILE)
        strata = CheXpertFileStrata(label_rows, pathology_labels(vocabulary))
    stratum_of = {study: strata.stratum(study) for study in kept}
    before = len(kept)
    kept = {study: image for study, image in kept.items() if stratum_of[study] is not None}
    flow.remove("no_strata_label", "no label for the strata", before - len(kept))

    # 6. a subject in the official test split never reaches the other splits
    test_subjects = {r.subject_id for r in split_rows if r.split == OFFICIAL_TEST}
    other_subjects = {r.subject_id for r in split_rows if r.split != OFFICIAL_TEST}
    overlap = test_subjects & other_subjects
    before = len(kept)
    kept = {
        study: image
        for study, image in kept.items()
        if official[study] == OFFICIAL_TEST or image.subject_id not in overlap
    }
    flow.remove(
        "subject_also_in_official_test",
        "train or validate study of a subject also in the official test split",
        before - len(kept),
    )

    # 7. splits
    eligible = []
    for study, image in kept.items():
        stratum = stratum_of[study]
        assert stratum is not None  # filtered above
        eligible.append(Study(image.subject_id, study, image.dicom_id, official[study], stratum))
    splits = assign_splits(eligible, seed, pilot_size, confirm_size)
    check_splits(splits)
    flow.remove(
        "extra_study_test_patient",
        "TEST keeps one study per patient",
        splits.extra_test,
    )
    flow.remove(
        "extra_study_pilot_confirm_patient",
        "PILOT and CONFIRM keep one study per patient",
        splits.extra_pilot_confirm,
    )
    groups = _by_split(splits)
    flow.check(sum(len(group) for group in groups.values()))

    # 8. outputs
    out_dir.mkdir(parents=True, exist_ok=True)
    for split, group in groups.items():
        outputs.write_manifest(out_dir / outputs.MANIFEST_FILES[split], group, hash_key)
    outputs.write_flow(out_dir / outputs.FLOW_FILE, flow.rows)
    outputs.write_image_list(
        out_dir / outputs.IMAGE_LIST_FILE, (*splits.pilot, *splits.confirm, *splits.test)
    )
    outputs.write_image_list(out_dir / outputs.POOL_IMAGE_LIST_FILE, splits.pool)
    written = {
        name: file_sha256(out_dir / name)
        for name in outputs.ALL_FILES
        if name != outputs.METADATA_FILE
    }
    counts = {split: _counts(group) for split, group in groups.items()}
    outputs.write_metadata(
        out_dir / outputs.METADATA_FILE,
        {
            "counts": counts,
            "dataset_versions": DATASET_VERSIONS,
            "flow": {"start": flow.start, "final": flow.final},
            "input_files": input_files,
            "official_test_overlap_subjects": len(overlap),
            "outputs": written,
            "reports": {"read": reports_read, "digest": digest.hexdigest()},
            "seed": seed,
            "sizes": {"pilot": pilot_size, "confirm": confirm_size},
            "strata_source": strata.name,
            "study_hash": STUDY_HASH_SCHEME,
            "vocabulary_sha256": vocabulary.sha256,
            "vocabulary_version": vocabulary.version,
        },
    )
    return Prepared(
        flow=tuple(flow.rows),
        counts=counts,
        official_test_overlap_subjects=len(overlap),
        input_files=input_files,
        reports_read=reports_read,
        reports_digest=digest.hexdigest(),
        output_files=written,
        metadata_sha256=file_sha256(out_dir / outputs.METADATA_FILE),
    )
