"""Write or verify SHA-256 checksums for the read-only spec copies in docs/spec/.

Usage:
    python scripts/spec_checksums.py --write   # after deliberately updating a spec file
    python scripts/spec_checksums.py --check   # CI and pre-commit

Cross-platform (no dependence on sha256sum/shasum).
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

SPEC_DIR = Path("docs/spec")
SUMS_FILE = SPEC_DIR / "SHA256SUMS"
PATTERNS = ("*.md", "*.yaml", "*.yml")


def spec_files() -> list[Path]:
    files: set[Path] = set()
    for pattern in PATTERNS:
        files.update(SPEC_DIR.glob(pattern))
    return sorted(files)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write() -> int:
    lines = [f"{digest(p)}  {p.name}" for p in spec_files()]
    # LF on every platform: docs/spec/ is stored byte for byte (.gitattributes -text)
    SUMS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {len(lines)} checksums to {SUMS_FILE}")
    return 0


def check() -> int:
    if not SUMS_FILE.exists():
        print(f"Missing {SUMS_FILE}. Run with --write after adding the spec files.")
        return 1
    expected: dict[str, str] = {}
    for line in SUMS_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            h, name = line.split(maxsplit=1)
            expected[name.strip()] = h
    actual = {p.name: digest(p) for p in spec_files()}
    ok = True
    for name in sorted(set(expected) | set(actual)):
        if name not in actual:
            print(f"MISSING  {name}")
            ok = False
        elif name not in expected:
            print(f"UNLISTED {name}")
            ok = False
        elif expected[name] != actual[name]:
            print(f"CHANGED  {name}")
            ok = False
    if ok:
        print(f"OK: {len(actual)} spec files match {SUMS_FILE}")
        return 0
    print(
        "Spec files differ from SHA256SUMS. If the change is deliberate, run --write "
        "and record it in docs/decisions/."
    )
    return 1


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args()
    return write() if args.write else check()


if __name__ == "__main__":
    sys.exit(main())
