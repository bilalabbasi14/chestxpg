"""Seeded samples drawn from a split manifest (spec v0.8 §8.4: DEV_r and VAL_r from POOL, and
the P2 gate-noise sample; decision 0014 amendment 2026-11-25).

A draw keeps one study per patient (a seeded choice among the patient's studies), orders the
patients by a SHA-256 of (seed, purpose, subject ID), and takes the first `size`. Patients of
earlier draws given in `exclude` are left out, so draws never share a patient. Too few
patients is an error: a size is never silently reduced (§8.4).

The output is a manifest in the split manifests' own columns (positions renumbered), the
image list for downloading its images, and a record of how it was drawn. Existing outputs are
never replaced. Errors name files and counts, never IDs.
"""

import csv
import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from chestxpg.data.errors import DataFileError
from chestxpg.data.hashing import file_sha256, study_hash
from chestxpg.data.outputs import MANIFEST_COLUMNS
from chestxpg.data.references import read_manifest

# the three outputs of a draw: (prefix, suffix)
DRAW_FILES = (("manifest_", ".csv"), ("images_", ".txt"), ("draw_", ".json"))


@dataclass(frozen=True)
class Draw:
    name: str
    studies: int
    eligible_patients: int
    manifest_sha256: str


def _rank(seed: int, purpose: str, value: str) -> str:
    return hashlib.sha256(f"{seed}|{purpose}|{value}".encode()).hexdigest()


def _subjects(path: Path) -> set[str]:
    return {row.subject_id for row in read_manifest(path)}


def draw_sample(
    source: Path,
    out_dir: Path,
    name: str,
    hash_key: bytes,
    *,
    seed: int,
    size: int,
    exclude: Sequence[Path] = (),
) -> Draw:
    """Draw `size` studies, one per patient, from the manifest `source` into
    `out_dir/manifest_<name>.csv`, `images_<name>.txt` and `draw_<name>.json`."""
    if size < 1:
        raise ValueError("size must be at least 1")
    if not name.isidentifier():
        raise ValueError("name must be a plain identifier")
    outputs = [out_dir / f"{prefix}{name}{suffix}" for prefix, suffix in DRAW_FILES]
    for path in outputs:
        if path.exists():
            raise DataFileError(f"{path.name}: already exists")
    rows = read_manifest(source)
    for line, row in enumerate(rows, start=2):
        if study_hash(row.study_id, hash_key) != row.study_hash:
            raise DataFileError(
                f"{source.name}: line {line}: the study hash does not match the key"
            )
    excluded: set[str] = set()
    for path in exclude:
        excluded |= _subjects(path)
    with source.open(encoding="utf-8", newline="") as handle:
        raw = list(csv.reader(handle, strict=True))[1:]
    by_study = {values[MANIFEST_COLUMNS.index("study_id")]: values for values in raw}

    chosen: dict[str, str] = {}  # subject -> study
    purpose = f"draw-{name}"
    for row in rows:
        if row.subject_id in excluded:
            continue
        current = chosen.get(row.subject_id)
        if current is None or _rank(seed, f"{purpose}-study", row.study_id) < _rank(
            seed, f"{purpose}-study", current
        ):
            chosen[row.subject_id] = row.study_id
    if len(chosen) < size:
        raise DataFileError(
            f"{source.name}: {len(chosen)} eligible patients, fewer than the {size} asked"
        )
    patients = sorted(chosen, key=lambda subject: _rank(seed, purpose, subject))[:size]
    manifest, images, record = outputs
    out_dir.mkdir(parents=True, exist_ok=True)
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(MANIFEST_COLUMNS)
        for position, subject in enumerate(patients, start=1):
            values = list(by_study[chosen[subject]])
            values[MANIFEST_COLUMNS.index("position")] = str(position)
            writer.writerow(values)
    image_column = MANIFEST_COLUMNS.index("image_path")
    with images.open("w", encoding="utf-8", newline="\n") as handle:
        handle.writelines(f"{by_study[chosen[s]][image_column]}\n" for s in patients)
    digest = file_sha256(manifest)
    record.write_text(
        json.dumps(
            {
                "name": name,
                "source": source.name,
                "source_sha256": file_sha256(source),
                "seed": seed,
                "purpose": purpose,
                "size": size,
                "eligible_patients": len(chosen),
                "excluded": [{"manifest": p.name, "sha256": file_sha256(p)} for p in exclude],
                "manifest_sha256": digest,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return Draw(name=name, studies=size, eligible_patients=len(chosen), manifest_sha256=digest)


def drawn_subjects(manifests: Iterable[Path]) -> set[str]:
    """The patients of earlier draws (for checks)."""
    subjects: set[str] = set()
    for path in manifests:
        subjects |= _subjects(path)
    return subjects
