"""Score generated Findings against reference Findings (spec v0.7 §7.5, §10.1-10.3; decision 0015).

    uv run python scripts/score_reports.py --generated <file> --reference <file> --out <dir> \\
        [--evaluators chexbert,radgraph,green] \\
        --chexbert-checkpoint <chexbert.pth> --chexbert-revision <rev> --chexbert-sha256 <hex> \\
        --radgraph-checkpoint <path> --radgraph-source {physionet,rrg-scorers} \\
            --radgraph-revision <rev> --radgraph-sha256 <hex> \\
        --green-model <dir> --green-revision <rev> --green-sha256 <hex>

Each input is a JSON Lines file, one study per line: {"study_hash": "<64 hex>", "text": "..."}.
Both must hold the same studies. Each selected evaluator's checkpoint is checked against its
revision and SHA-256 before its model is loaded; a directory is hashed over its files.

Outputs (`scores.jsonl`, per-study scores; `summary.json`, counts, pins and hashes) go to a
directory outside the repository, because they are keyed by study hash and derived from
dataset text. Existing outputs are never overwritten. The script prints counts only: never
report text, study hashes, paths or checkpoint hashes.

No model adapter can load weights yet: they need optional dependencies that are not approved
(decision 0015). Until then the script stops after checking the checkpoints.
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from chestxpg.evaluation import (
    CHEXBERT_SOURCE,
    GREEN_SOURCE,
    RADGRAPH_SOURCES,
    AdapterUnavailable,
    CheckpointPin,
    CheckpointSource,
    CheXbertEvaluator,
    CheXbertLabeler,
    EvaluationError,
    Evaluator,
    GreenCategories,
    GreenEvaluator,
    LabelTables,
    RadGraphEvaluator,
    load_chexbert_model,
    load_green_model,
    load_radgraph_model,
    verify_checkpoint,
)
from chestxpg.evaluation.run import (
    pair_reports,
    read_reports,
    refuse_existing,
    score_pairs,
    summarize,
    write_outputs,
)
from chestxpg.vocab import VocabularyError, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v0.2.yaml"
EVALUATORS = ("chexbert", "radgraph", "green")
# Each evaluator's model loader; replaced by stubs in tests.
LOADERS: dict[str, Callable[[Path], Any]] = {
    "chexbert": load_chexbert_model,
    "radgraph": load_radgraph_model,
    "green": load_green_model,
}
# Each evaluator's arguments: (checkpoint path, revision, SHA-256), plus RadGraph's source.
CHECKPOINT_FLAGS = {
    "chexbert": ("--chexbert-checkpoint", "--chexbert-revision", "--chexbert-sha256"),
    "radgraph": ("--radgraph-checkpoint", "--radgraph-revision", "--radgraph-sha256"),
    "green": ("--green-model", "--green-revision", "--green-sha256"),
}


def _evaluator_list(value: str) -> tuple[str, ...]:
    names = {name.strip() for name in value.split(",") if name.strip()}
    unknown = sorted(names - set(EVALUATORS))
    if unknown or not names:
        raise argparse.ArgumentTypeError(f"choose from {', '.join(EVALUATORS)}")
    return tuple(name for name in EVALUATORS if name in names)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Score generated Findings against references.")
    parser.add_argument("--generated", type=Path, required=True, help="generated reports (JSONL)")
    parser.add_argument("--reference", type=Path, required=True, help="reference reports (JSONL)")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--vocab", type=Path, default=DEFAULT_VOCABULARY)
    parser.add_argument(
        "--evaluators",
        type=_evaluator_list,
        default=EVALUATORS,
        help=f"comma-separated subset of {','.join(EVALUATORS)} (default: all)",
    )
    for name, (path_flag, revision_flag, sha_flag) in CHECKPOINT_FLAGS.items():
        parser.add_argument(path_flag, type=Path, help=f"local {name} checkpoint")
        parser.add_argument(revision_flag, help=f"pinned {name} revision")
        parser.add_argument(sha_flag, help=f"pinned {name} SHA-256")
    parser.add_argument("--radgraph-source", choices=sorted(RADGRAPH_SOURCES))
    return parser


def _value(args: argparse.Namespace, flag: str) -> Any:
    return getattr(args, flag.removeprefix("--").replace("-", "_"))


def _missing_arguments(args: argparse.Namespace) -> list[str]:
    flags = [f for name in args.evaluators for f in CHECKPOINT_FLAGS[name]]
    if "radgraph" in args.evaluators:
        flags.append("--radgraph-source")
    return [flag for flag in flags if _value(args, flag) is None]


def _source(args: argparse.Namespace, name: str) -> CheckpointSource:
    if name == "chexbert":
        return CHEXBERT_SOURCE
    if name == "radgraph":
        return RADGRAPH_SOURCES[args.radgraph_source]
    return GREEN_SOURCE


def _evaluators(
    args: argparse.Namespace, tables: LabelTables, categories: GreenCategories
) -> list[Evaluator]:
    """Check every selected checkpoint against its pin, then load the models."""
    checkpoints: dict[str, tuple[Path, CheckpointPin]] = {}
    for name in args.evaluators:
        path_flag, revision_flag, sha_flag = CHECKPOINT_FLAGS[name]
        try:
            pin = CheckpointPin(
                source=_source(args, name),
                revision=_value(args, revision_flag),
                sha256=_value(args, sha_flag),
            )
        except ValidationError:
            raise EvaluationError(
                f"{name}: {sha_flag} must be 64 lowercase hex digits and {revision_flag} non-empty"
            ) from None
        checkpoints[name] = (_value(args, path_flag), pin)
    for path, pin in checkpoints.values():
        verify_checkpoint(path, pin)
    evaluators: list[Evaluator] = []
    for name, (path, pin) in checkpoints.items():
        model = LOADERS[name](path)
        if name == "chexbert":
            evaluators.append(CheXbertEvaluator(CheXbertLabeler(model, tables, checkpoint=pin)))
        elif name == "radgraph":
            evaluators.append(RadGraphEvaluator(model, checkpoint=pin))
        else:
            evaluators.append(GreenEvaluator(model, categories, checkpoint=pin))
    return evaluators


def _report(summary: dict[str, Any]) -> None:
    if summary["simulated"]:
        print("SIMULATED: stub models; these scores are not results")
    print(f"studies scored: {summary['studies']}")
    for name, counts in summary["counts"].items():
        groups: dict[str, list[str]] = {}
        for key, total in counts.items():
            if key.count(".") > 1:  # per-label counts: in summary.json only
                continue
            group, _, kind = key.rpartition(".")
            groups.setdefault(group, []).append(f"{kind.replace('_', ' ')} {total}")
        if not groups:
            print(f"{name}: studies scored {summary['studies']}")
        for group, parts in groups.items():
            print(f"{name}{' ' + group if group else ''}: {', '.join(parts)}")


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    if args.out.resolve().is_relative_to(REPO_ROOT.resolve()):
        print(
            "error: --out is inside the repository: the scores are keyed by study hash and "
            "derived from dataset text, so give a directory outside it",
            file=sys.stderr,
        )
        return 2
    missing = _missing_arguments(args)
    if missing:
        print(f"error: give {', '.join(missing)}", file=sys.stderr)
        return 2
    try:
        refuse_existing(args.out)
        try:
            vocabulary = load_vocabulary(args.vocab)
        except OSError:
            raise EvaluationError("--vocab: cannot be read") from None
        tables = LabelTables.from_vocabulary(vocabulary)
        categories = GreenCategories.from_vocabulary(vocabulary)
        generated = read_reports(args.generated, "generated")
        reference = read_reports(args.reference, "reference")
        pairs = pair_reports(generated.texts, reference.texts)
        evaluators = _evaluators(args, tables, categories)
        scores = score_pairs(pairs, evaluators)
        summary = summarize(scores, [e.info for e in evaluators])
        summary["vocabulary"] = {"version": vocabulary.version, "sha256": vocabulary.sha256}
        summary["inputs"] = {
            side: {"sha256": reports.sha256, "studies": len(reports.texts)}
            for side, reports in (("generated", generated), ("reference", reference))
        }
        written = write_outputs(args.out, scores, summary)
    except AdapterUnavailable as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (EvaluationError, VocabularyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:  # its message would hold a path
        print(f"error: a file cannot be read or written ({type(error).__name__})", file=sys.stderr)
        return 1
    _report(written)
    return 0


if __name__ == "__main__":
    sys.exit(main())
