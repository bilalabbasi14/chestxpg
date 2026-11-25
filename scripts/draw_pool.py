"""Draw a seeded sample from POOL (spec v0.8 §8.4; decision 0014 amendment 2026-11-25): one
study per patient, patients ordered by a SHA-256 of (seed, purpose, subject ID), patients of
earlier draws left out.

    uv run python scripts/draw_pool.py --name p2 --seed 1 --size 800 \\
        [--exclude <earlier draw name> ...] [--manifest-dir <dir>]

Writes `manifest_<name>.csv`, `images_<name>.txt` (for `wget -i ... --base=<MIMIC-CXR-JPG
URL>`) and `draw_<name>.json` next to the split manifests, never replacing a file. Every POOL
row's hash is checked against the key first. Prints counts and file names only.
"""

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from chestxpg.data import DataFileError, load_hash_key
from chestxpg.data.draws import draw_sample
from chestxpg.data.hashing import HASH_KEY_FILE
from chestxpg.data.outputs import MANIFEST_FILES

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_DIR_VARIABLE = "CHESTXPG_MANIFEST_DIR"


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Draw a seeded sample from POOL.")
    parser.add_argument("--name", required=True, help="the draw's name, e.g. p2 or val_1")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--size", type=_positive, required=True)
    parser.add_argument("--exclude", action="append", default=[], help="an earlier draw's name")
    parser.add_argument("--manifest-dir", type=Path, help=f"default: ${MANIFEST_DIR_VARIABLE}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    folder = args.manifest_dir or os.environ.get(MANIFEST_DIR_VARIABLE)
    if not folder:
        print(f"error: give --manifest-dir or set {MANIFEST_DIR_VARIABLE}", file=sys.stderr)
        return 2
    manifest_dir = Path(folder)
    try:
        draw = draw_sample(
            manifest_dir / MANIFEST_FILES["pool"],
            manifest_dir,
            args.name,
            load_hash_key(os.environ, REPO_ROOT / HASH_KEY_FILE),
            seed=args.seed,
            size=args.size,
            exclude=[manifest_dir / f"manifest_{name}.csv" for name in args.exclude],
        )
    except (DataFileError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:  # its message would hold a path
        print(f"error: a file cannot be read ({type(error).__name__})", file=sys.stderr)
        return 1
    print(
        f"draw {draw.name}: {draw.studies} studies, one per patient, from "
        f"{draw.eligible_patients} eligible patients; wrote manifest_{draw.name}.csv, "
        f"images_{draw.name}.txt, draw_{draw.name}.json"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
