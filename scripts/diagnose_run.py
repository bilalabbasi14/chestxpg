"""Diagnostics of one run from its logs (decision 0019; spec v0.7 §5.2, §10.2, §12.3).

    uv run python scripts/diagnose_run.py RUN_DIR [--vocab FILE] [--templates FILE]
                                          [--arm-templates FILE] [--json]

Per node and template: calls and their outcomes, parse failures by reason and schema field,
answer distributions per concept, decisions (chosen and suggested actions, guidance calls),
the OTHER rate, concept_unmapped, final_check_failed by check, budget_floor and timing.

It prints only counts, timings and values from closed sets (the run's node IDs, the listed
template IDs, vocabulary concepts, enum values, check names, reason kinds and schema field
names). It never prints reply text, advice, reasons, report text, study IDs or hashes, or
paths; errors name neither the run folder nor any logged value.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from chestxpg.diagnostics import DiagnosticsError, diagnose, render_text
from chestxpg.validation import load_arm_template_ids, load_template_ids
from chestxpg.vocab import load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
DEFAULT_TEMPLATES = REPO_ROOT / "graphs" / "templates.txt"
DEFAULT_ARM_TEMPLATES = REPO_ROOT / "graphs" / "arm_templates.txt"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diagnostics of one run from its logs.")
    parser.add_argument("run_dir", type=Path, help="the run folder")
    parser.add_argument("--vocab", type=Path, default=DEFAULT_VOCABULARY)
    parser.add_argument("--templates", type=Path, default=DEFAULT_TEMPLATES)
    parser.add_argument("--arm-templates", type=Path, default=DEFAULT_ARM_TEMPLATES)
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)

    try:
        vocabulary = load_vocabulary(args.vocab)
        templates = (
            load_template_ids(args.templates) | load_arm_template_ids(args.arm_templates).all
        )
    except Exception:
        print("error: the vocabulary or a template manifest cannot be read", file=sys.stderr)
        return 2
    try:
        report = diagnose(args.run_dir, vocabulary, templates)
    except DiagnosticsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(report.model_dump_json(indent=2) if args.json else render_text(report), end="")
    if args.json:
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
