"""Export one run's final reports for scoring (spec v0.7 B2.16, §13 item 1; decision 0015).

    uv run python scripts/export_reports.py --run <run directory> --out <file.jsonl> \\
        [--allow-smoke]

Writes a report file: a header that labels the text machine-generated and names the run (run
ID, arm, split, graph, vocabulary, code version, scripted or not), then each study's final
report keyed by study hash. It is the `--generated` input of scripts/score_reports.py. The
file holds dataset-derived text, so the script refuses an output path inside the repository.
It never overwrites a file, and prints counts only: never report text, study hashes or paths.

A smoke-test run (split SMOKE) is refused unless --allow-smoke is given: its outputs come from
placeholder templates and are not results (decision 0016).
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from chestxpg.data import DataFileError
from chestxpg.evaluation import EvaluationError
from chestxpg.evaluation.exports import export_generated
from chestxpg.tracing import RunLogError

REPO_ROOT = Path(__file__).resolve().parent.parent


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export one run's final reports for scoring.")
    parser.add_argument("--run", type=Path, required=True, help="a run directory")
    parser.add_argument("--out", type=Path, required=True, help="the report file to write")
    parser.add_argument(
        "--allow-smoke",
        action="store_true",
        help="also export a smoke-test run (split SMOKE); its outputs are not results",
    )
    args = parser.parse_args(argv)

    if args.out.resolve().is_relative_to(REPO_ROOT.resolve()):
        print(
            "error: --out is inside the repository: the reports are dataset-derived text, so "
            "give a path outside it",
            file=sys.stderr,
        )
        return 2
    try:
        exported = export_generated(args.run, args.out, allow_smoke=args.allow_smoke)
    except RunLogError as error:
        print(f"error: --run: {error}", file=sys.stderr)
        return 1
    except (EvaluationError, DataFileError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:  # its message would hold a path
        print(f"error: a file cannot be read or written ({type(error).__name__})", file=sys.stderr)
        return 1
    if exported.smoke_test:
        print("SMOKE TEST: a smoke-test run, exported on request; its outputs are not results")
    if exported.simulated:
        print("SIMULATED: the run's outputs are scripted; its scores are not results")
    print(f"arm: {exported.label}")
    print(f"studies exported: {exported.studies}")
    print(f"empty reports: {exported.empty_reports}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
