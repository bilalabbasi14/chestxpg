"""Export the reference Findings of one split manifest's studies (decisions 0014 amendment, 0015).

    uv run python scripts/export_references.py --manifest <manifest_test.csv> \\
        --reports-dir <dir> --out <file.jsonl> [--offset N] [--limit N]

The manifest comes from scripts/prepare_data.py, which itself writes no text. The reports
directory (MIMIC-CXR 2.1.0, with `files/`) comes from the argument or CHESTXPG_REPORTS_DIR,
and the study-hash key from CHESTXPG_HASH_KEY or the git-ignored file .chestxpg-hash-key, as
for prepare_data.py: every manifest hash is checked against the key before any report is read.

Writes a report file: a header naming the manifest and its SHA-256, then each study's Findings
keyed by study hash. `--offset N --limit M` exports only the M studies after the first N in
manifest order, the studies `scripts/run_pilot.py --offset N --limit M` runs, so that the arms
and the references hold the same studies for scoring; the header then names N and M. It is the
`--reference` input of scripts/score_reports.py. The file holds dataset text, so the script
refuses an output path inside the repository, before reading anything. It never overwrites a
file, and prints counts only: never text, IDs, hashes or paths.
"""

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from chestxpg.data import DataFileError, load_hash_key
from chestxpg.data.hashing import HASH_KEY_FILE
from chestxpg.data.references import export_references

REPO_ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR_VARIABLE = "CHESTXPG_REPORTS_DIR"


def _nonnegative(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be at least 0")
    return number


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export the reference Findings of a manifest.")
    parser.add_argument("--manifest", type=Path, required=True, help="a split manifest (CSV)")
    parser.add_argument(
        "--reports-dir",
        type=Path,
        help=f"holds the reports under files/; default: ${REPORTS_DIR_VARIABLE}",
    )
    parser.add_argument("--out", type=Path, required=True, help="the report file to write")
    parser.add_argument(
        "--offset",
        type=_nonnegative,
        help="skip the first N studies, as run_pilot.py --offset N does",
    )
    parser.add_argument(
        "--limit",
        type=_positive,
        help="export the first N studies only, as run_pilot.py --limit N runs them",
    )
    args = parser.parse_args(argv)

    if args.out.resolve().is_relative_to(REPO_ROOT.resolve()):
        print(
            "error: --out is inside the repository: the Findings are dataset text, so give a "
            "path outside it",
            file=sys.stderr,
        )
        return 2
    reports_dir = args.reports_dir or os.environ.get(REPORTS_DIR_VARIABLE)
    if not reports_dir:
        print(f"error: give --reports-dir or set {REPORTS_DIR_VARIABLE}", file=sys.stderr)
        return 2
    try:
        hash_key = load_hash_key(os.environ, REPO_ROOT / HASH_KEY_FILE)
    except DataFileError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    try:
        exported = export_references(
            args.manifest,
            Path(reports_dir),
            args.out,
            hash_key,
            limit=args.limit,
            offset=args.offset,
        )
    except DataFileError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:  # its message would hold a path
        print(f"error: a file cannot be read or written ({type(error).__name__})", file=sys.stderr)
        return 1
    print(f"studies exported: {exported.studies}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
