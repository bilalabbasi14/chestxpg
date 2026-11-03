"""The M0 data pipeline for MIMIC-CXR (spec v0.7 §8; decision 0014).

    uv run python scripts/prepare_data.py --jpg-dir <dir> --reports-dir <dir> --out <dir> \\
        --seed <int>

The study-hash key comes from the environment variable CHESTXPG_HASH_KEY or the git-ignored file
.chestxpg-hash-key at the repository root; without one the script stops.

The directories come from the arguments or the environment variables CHESTXPG_JPG_DIR and
CHESTXPG_REPORTS_DIR. The JPG directory (MIMIC-CXR-JPG 2.1.0) holds
mimic-cxr-2.0.0-metadata.csv.gz, mimic-cxr-2.0.0-split.csv.gz and
mimic-cxr-2.0.0-chexpert.csv.gz. The reports directory (MIMIC-CXR 2.1.0) holds
cxr-study-list.csv.gz and the reports under files/. The manifests hold dataset IDs, so the script
refuses an output directory inside the repository. Existing outputs are never overwritten.

This script prints only counts and file hashes, never report text, IDs, paths or the key.
"""

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from chestxpg.data import (
    CONFIRM_SIZE,
    PILOT_SIZE,
    DataFileError,
    DataIntegrityError,
    Prepared,
    load_hash_key,
    prepare,
)
from chestxpg.data.hashing import HASH_KEY_FILE
from chestxpg.data.outputs import METADATA_FILE
from chestxpg.vocab import load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v0.2.yaml"
JPG_DIR_VARIABLE = "CHESTXPG_JPG_DIR"
REPORTS_DIR_VARIABLE = "CHESTXPG_REPORTS_DIR"


def _report(prepared: Prepared) -> None:
    print("inclusion flow")
    for row in prepared.flow:
        print(f"  {row.step}: removed {row.removed}, remaining {row.remaining}")
    print("splits")
    for split, counts in prepared.counts.items():
        print(
            f"  {split}: {counts['studies']} studies, {counts['patients']} patients, "
            f"{counts['normal']} normal, {counts['abnormal']} abnormal"
        )
    print(
        f"subjects in the official test split and in train or validate: "
        f"{prepared.official_test_overlap_subjects}"
    )
    print("input files (SHA-256)")
    for name, digest in sorted(prepared.input_files.items()):
        print(f"  {name}: {digest}")
    print(f"reports read: {prepared.reports_read}, digest {prepared.reports_digest}")
    print("output files (SHA-256)")
    for name, digest in sorted(prepared.output_files.items()):
        print(f"  {name}: {digest}")
    print(f"  {METADATA_FILE}: {prepared.metadata_sha256}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the M0 split manifests for MIMIC-CXR.")
    parser.add_argument(
        "--jpg-dir",
        type=Path,
        help=f"holds the metadata, split and CheXpert files; default: ${JPG_DIR_VARIABLE}",
    )
    parser.add_argument(
        "--reports-dir",
        type=Path,
        help=f"holds the study list and files/; default: ${REPORTS_DIR_VARIABLE}",
    )
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--seed", type=int, required=True, help="seed of every split choice")
    parser.add_argument("--vocab", type=Path, default=DEFAULT_VOCABULARY)
    parser.add_argument("--pilot-size", type=int, default=PILOT_SIZE)
    parser.add_argument("--confirm-size", type=int, default=CONFIRM_SIZE)
    args = parser.parse_args(argv)

    if args.out.resolve().is_relative_to(REPO_ROOT.resolve()):
        print(
            "error: --out is inside the repository: the manifests hold dataset IDs, "
            "so give a directory outside it",
            file=sys.stderr,
        )
        return 2
    jpg_dir = args.jpg_dir or os.environ.get(JPG_DIR_VARIABLE)
    reports_dir = args.reports_dir or os.environ.get(REPORTS_DIR_VARIABLE)
    for value, flag, variable in (
        (jpg_dir, "--jpg-dir", JPG_DIR_VARIABLE),
        (reports_dir, "--reports-dir", REPORTS_DIR_VARIABLE),
    ):
        if not value:
            print(f"error: give {flag} or set {variable}", file=sys.stderr)
            return 2
    try:
        hash_key = load_hash_key(os.environ, REPO_ROOT / HASH_KEY_FILE)
    except DataFileError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    try:
        prepared = prepare(
            Path(jpg_dir),
            Path(reports_dir),
            args.out,
            load_vocabulary(args.vocab),
            seed=args.seed,
            hash_key=hash_key,
            pilot_size=args.pilot_size,
            confirm_size=args.confirm_size,
        )
    except (DataFileError, DataIntegrityError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    _report(prepared)
    return 0


if __name__ == "__main__":
    sys.exit(main())
