"""The judging counts of a template round on PILOT (task 3d; researcher decisions 2026-11-23,
O2 and O3), without evaluators.

    uv run python scripts/pilot_counts.py --run <arm-D run directory> \\
        --manifest <manifest_pilot.csv> [--jpg-dir <dir>] [--copy-at 3] [--json]

For the run's studies it prints, per active concept with a CheXpert label: the studies whose
final evidence holds it present (present_definite or present_probable), those that hold it only
indeterminate, and the reference: the studies whose MIMIC-CXR-JPG CheXpert label for it is
positive or uncertain (the label file M0 reads, in --jpg-dir or CHESTXPG_JPG_DIR). Then list
copying per region read (at least --copy-at findings of one read with one assertion), the
not-assessed regions, the findings items answered not_seen, the reads that answer one concept
both not_seen and with an assertion (conflicts), and the guidance counts.

Every manifest row's study hash is checked against the key (CHESTXPG_HASH_KEY or the git-ignored
file .chestxpg-hash-key) before the labels are read, and every study of the run must be in the
manifest. It prints counts and fixed names only (concept IDs, node IDs, region IDs, the run ID):
never study IDs, hashes, report or reply text, or paths.
"""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from chestxpg.data import DataFileError, layout, load_hash_key
from chestxpg.data.hashing import HASH_KEY_FILE, study_hash
from chestxpg.data.readers import read_chexpert
from chestxpg.data.references import read_manifest
from chestxpg.data.strata import chexpert_label_columns
from chestxpg.diagnostics import RoundCounts, round_counts
from chestxpg.tracing import RunLogError, load_run
from chestxpg.vocab import Vocabulary, VocabularyError, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v0.2.yaml"
JPG_DIR_VARIABLE = "CHESTXPG_JPG_DIR"
# researcher decision 2026-11-23 (O3): a read copies its list when three findings share one
# assertion; a positive or uncertain CheXpert label names the finding (O2)
DEFAULT_COPY_AT = 3
REFERENCE_VALUES = (1.0, -1.0)


class Refused(Exception):
    pass


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The judging counts of a template round.")
    parser.add_argument("--run", type=Path, required=True, help="an arm-D run directory")
    parser.add_argument("--manifest", type=Path, required=True, help="its split manifest (CSV)")
    parser.add_argument(
        "--jpg-dir", type=Path, help=f"holds the CheXpert label file; default: ${JPG_DIR_VARIABLE}"
    )
    parser.add_argument("--vocab", type=Path, default=DEFAULT_VOCABULARY)
    parser.add_argument(
        "--copy-at",
        type=int,
        default=DEFAULT_COPY_AT,
        help=f"findings of one read with one assertion that count as list copying "
        f"(default {DEFAULT_COPY_AT})",
    )
    parser.add_argument("--json", action="store_true", help="print the counts as JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        summary = _summary(args)
    except Refused as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (DataFileError, RunLogError, VocabularyError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:  # its message would hold a path
        print(f"error: a file cannot be read ({type(error).__name__})", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2) if args.json else _text(summary))
    return 0


def _summary(args: argparse.Namespace) -> dict[str, Any]:
    jpg_dir = args.jpg_dir or os.environ.get(JPG_DIR_VARIABLE)
    if not jpg_dir:
        raise Refused(f"give --jpg-dir or set {JPG_DIR_VARIABLE}")
    hash_key = load_hash_key(os.environ, REPO_ROOT / HASH_KEY_FILE)
    vocabulary = load_vocabulary(args.vocab)
    try:
        run = load_run(args.run)
    except RunLogError:
        raise RunLogError("--run: not the logs of a graph run") from None
    counts = round_counts(run, vocabulary, copy_at=args.copy_at)

    rows = read_manifest(args.manifest)
    for line, row in enumerate(rows, start=2):
        if study_hash(row.study_id, hash_key) != row.study_hash:
            raise DataFileError(
                f"{args.manifest.name}: line {line}: the study hash does not match the key"
            )
    study_of = {row.study_hash: row.study_id for row in rows}
    if set(counts.studies) - set(study_of):
        raise DataFileError(f"a study of the run is not in the manifest {args.manifest.name}")
    columns = sorted(chexpert_label_columns(vocabulary))
    labels = {
        r.study_id: r.labels for r in read_chexpert(Path(jpg_dir) / layout.CHEXPERT_FILE, columns)
    }
    wanted = [study_of[h] for h in counts.studies]
    if any(s not in labels for s in wanted):
        raise DataFileError(f"a study of the run has no row in {layout.CHEXPERT_FILE}")
    return _as_dict(counts, vocabulary, [labels[s] for s in wanted])


def _as_dict(
    counts: RoundCounts, vocabulary: Vocabulary, labels: list[dict[str, float | None]]
) -> dict[str, Any]:
    concepts: dict[str, dict[str, int]] = {}
    for concept_id in vocabulary.active_concept_ids():
        label = vocabulary.concept(concept_id).chexpert_label
        if not label:
            continue
        concepts[concept_id] = {
            "present": sum(concept_id in s.present for s in counts.studies.values()),
            "indeterminate": sum(concept_id in s.indeterminate for s in counts.studies.values()),
            "reference": sum(row.get(label) in REFERENCE_VALUES for row in labels),
        }
    return {
        "run_id": counts.run_id,
        "studies": len(counts.studies),
        "concepts": concepts,
        "list_copying": {
            node: {"reads": c.reads, "copied": c.copied}
            for node, c in sorted(counts.list_copying.items())
        },
        "not_assessed": counts.not_assessed,
        "not_seen": dict(sorted(counts.not_seen.items())),
        "not_seen_conflicts": dict(sorted(counts.not_seen_conflicts.items())),
        "guidance": {
            "calls": counts.guidance.calls,
            "discarded": counts.guidance.discarded,
            "suggestion_line": counts.guidance.suggestion_line,
            "invalid_choice": counts.guidance.invalid_choice,
        },
    }


def _share(part: int, whole: int) -> str:
    return f"{part / whole:.2f}" if whole else "-"


def _text(summary: dict[str, Any]) -> str:
    lines = [
        f"pilot counts: run {summary['run_id']}, {summary['studies']} studies "
        "(reference: CheXpert label positive or uncertain)",
        "",
        f"{'concept':28} {'present':>8} {'indeterminate':>14} {'reference':>10} "
        f"{'present/reference':>18}",
    ]
    for concept, c in summary["concepts"].items():
        ratio = f"{c['present'] / c['reference']:.2f}" if c["reference"] else "-"
        lines.append(
            f"{concept:28} {c['present']:>8} {c['indeterminate']:>14} {c['reference']:>10} "
            f"{ratio:>18}"
        )
    lines += ["", "list copying per region read (copied of parsed reads):"]
    for node, c in summary["list_copying"].items():
        lines.append(
            f"  {node:28} {c['copied']:>4} of {c['reads']:<4} ({_share(c['copied'], c['reads'])})"
        )
    lines += ["", "not assessed (studies per region):"]
    lines += [f"  {region:28} {n}" for region, n in summary["not_assessed"].items()]
    lines += ["", "not_seen items per concept:"]
    lines += [f"  {concept:28} {n}" for concept, n in summary["not_seen"].items()] or ["  (none)"]
    lines += ["", "not_seen conflicts (reads answering a concept both not_seen and seen):"]
    conflicts = summary["not_seen_conflicts"].items()
    lines += [f"  {concept:28} {n}" for concept, n in conflicts] or ["  (none)"]
    g = summary["guidance"]
    lines += [
        "",
        f"guidance: calls {g['calls']}; advice discarded {g['discarded']} "
        f"({_share(g['discarded'], g['calls'])}); suggested-action line {g['suggestion_line']} "
        f"({_share(g['suggestion_line'], g['calls'])}); invalid_choice {g['invalid_choice']}",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
