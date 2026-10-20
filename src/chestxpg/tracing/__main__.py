"""Command line: `python -m chestxpg.tracing summarize <run_dir> [--vocab PATH]`
(spec §12.3; decision 0011).

Writes `summary.json` and `summary.md` into the run directory and prints the Markdown.
Exit status 0 on success, 2 for an unreadable run, a vocabulary that is not the run's, or
an unreadable vocabulary file.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from chestxpg.tracing.errors import RunLogError, TracingError
from chestxpg.tracing.measures import SUMMARY_MD, summarize
from chestxpg.vocab.errors import VocabularyError
from chestxpg.vocab.vocabulary import load_vocabulary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m chestxpg.tracing", description="Run-log tools (decision 0011)."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    summary = commands.add_parser(
        "summarize", help="write summary.json and summary.md for a run directory"
    )
    summary.add_argument("run_dir", type=Path, help="run directory written by JsonlTracer")
    summary.add_argument(
        "--vocab",
        type=Path,
        default=None,
        help="the run's vocabulary file (hash-checked); enables the unanswered "
        "pertinent-negative rate",
    )
    args = parser.parse_args(argv)

    try:
        vocabulary = load_vocabulary(args.vocab) if args.vocab is not None else None
        summarize(args.run_dir, vocabulary=vocabulary)
    except (RunLogError, TracingError, VocabularyError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    sys.stdout.write((args.run_dir / SUMMARY_MD).read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
