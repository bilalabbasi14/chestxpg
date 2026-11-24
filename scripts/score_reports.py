"""Score generated Findings against reference Findings, arm by arm (spec v0.7 §7.5, §10.1-10.3;
decision 0015).

    uv run python scripts/score_reports.py --generated <file> [--generated <file> ...] \\
        --reference <file> --out <dir> [--evaluators chexbert,radgraph,green] \\
        --chexbert-checkpoint <chexbert.pth> --chexbert-revision <rev> --chexbert-sha256 <hex> \\
        --chexbert-bert-dir <dir> --chexbert-bert-revision <rev> --chexbert-bert-sha256 <hex> \\
        --radgraph-checkpoint <model.tar.gz> --radgraph-revision <rev> --radgraph-sha256 <hex> \\
        --radgraph-bert-dir <dir> --radgraph-bert-revision <rev> --radgraph-bert-sha256 <hex> \\
        --green-model <dir> --green-revision <rev> --green-sha256 <hex>

The inputs are report files: one per arm from scripts/export_reports.py (each names its arm in
its header) and one from scripts/export_references.py. Every arm must hold the reference's
studies. Each selected evaluator's files are checked against their revision and SHA-256 before
its model loads; a directory is hashed over its files. CheXbert also needs a local copy of
bert-base-uncased (its tokenizer and configuration) and reads its heads from
config/chexbert.yaml. RadGraph needs the PhysioNet release's model.tar.gz and a local copy of
PubMedBERT, the transformer its configuration names.

Outputs (`scores.jsonl`, per study, arm and evaluator; `summary.json`, counts per arm, GREEN's
unparsed rate per arm and complete-case count, pins and hashes) go to a directory outside the
repository, because they are keyed by study hash and derived from dataset text. Existing
outputs are never overwritten. The script prints counts only: never report text, study
hashes, paths or checkpoint hashes.

The real models need `uv sync --extra evaluators`. RadGraph has no approved inference yet, so
select `--evaluators chexbert,green` until it has (decision 0015).
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from chestxpg.data.report_files import ReportFile, ReportKind
from chestxpg.evaluation import (
    BERT_BASE_UNCASED_SOURCE,
    CHEXBERT_SOURCE,
    GREEN_AUTHORS_BATCH_SIZE,
    GREEN_SOURCE,
    PUBMEDBERT_SOURCE,
    RADGRAPH_SOURCE,
    AdapterUnavailable,
    CheckpointPin,
    CheckpointSource,
    CheXbertEvaluator,
    CheXbertHeads,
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
    pair_arms,
    read_input,
    refuse_existing,
    score_arms,
    summarize,
    write_outputs,
)
from chestxpg.vocab import VocabularyError, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
DEFAULT_CHEXBERT_CONFIG = REPO_ROOT / "config" / "chexbert.yaml"
EVALUATORS = ("chexbert", "radgraph", "green")
# Each evaluator's model loader; replaced by stubs in tests.
LOADERS: dict[str, Callable[..., Any]] = {
    "chexbert": load_chexbert_model,
    "radgraph": load_radgraph_model,
    "green": load_green_model,
}
# Each evaluator's pinned files: (role, path flag, revision flag, SHA-256 flag, source).
PINNED: dict[str, tuple[tuple[str, str, str, str, CheckpointSource], ...]] = {
    "chexbert": (
        ("checkpoint", "--chexbert-checkpoint", "--chexbert-revision", "--chexbert-sha256",
         CHEXBERT_SOURCE),
        ("bert", "--chexbert-bert-dir", "--chexbert-bert-revision", "--chexbert-bert-sha256",
         BERT_BASE_UNCASED_SOURCE),
    ),
    "radgraph": (
        ("checkpoint", "--radgraph-checkpoint", "--radgraph-revision", "--radgraph-sha256",
         RADGRAPH_SOURCE),
        ("bert", "--radgraph-bert-dir", "--radgraph-bert-revision", "--radgraph-bert-sha256",
         PUBMEDBERT_SOURCE),
    ),
    "green": (
        ("checkpoint", "--green-model", "--green-revision", "--green-sha256", GREEN_SOURCE),
    ),
}  # fmt: skip


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _evaluator_list(value: str) -> tuple[str, ...]:
    names = {name.strip() for name in value.split(",") if name.strip()}
    unknown = sorted(names - set(EVALUATORS))
    if unknown or not names:
        raise argparse.ArgumentTypeError(f"choose from {', '.join(EVALUATORS)}")
    return tuple(name for name in EVALUATORS if name in names)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Score generated Findings against references.")
    parser.add_argument(
        "--generated",
        type=Path,
        action="append",
        required=True,
        help="one arm's generated report file; repeat for each arm",
    )
    parser.add_argument("--reference", type=Path, required=True, help="the reference report file")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--vocab", type=Path, default=DEFAULT_VOCABULARY)
    parser.add_argument("--chexbert-config", type=Path, default=DEFAULT_CHEXBERT_CONFIG)
    parser.add_argument(
        "--evaluators",
        type=_evaluator_list,
        default=EVALUATORS,
        help=f"comma-separated subset of {','.join(EVALUATORS)} (default: all)",
    )
    parser.add_argument(
        "--green-batch-size",
        type=_positive,
        default=GREEN_AUTHORS_BATCH_SIZE,
        help=f"pairs GREEN judges at a time (default {GREEN_AUTHORS_BATCH_SIZE}, its authors'); "
        "lower it only to fit the GPU, and keep it fixed across scoring runs",
    )
    for name, pins in PINNED.items():
        for role, path_flag, revision_flag, sha_flag, _ in pins:
            parser.add_argument(path_flag, type=Path, help=f"local {name} {role}")
            parser.add_argument(revision_flag, help=f"pinned {name} {role} revision")
            parser.add_argument(sha_flag, help=f"pinned {name} {role} SHA-256")
    return parser


def _value(args: argparse.Namespace, flag: str) -> Any:
    return getattr(args, flag.removeprefix("--").replace("-", "_"))


def _missing_arguments(args: argparse.Namespace) -> list[str]:
    flags = [f for name in args.evaluators for pin in PINNED[name] for f in pin[1:4]]
    return [flag for flag in flags if _value(args, flag) is None]


def _pins(args: argparse.Namespace) -> dict[str, dict[str, tuple[Path, CheckpointPin]]]:
    """Every selected evaluator's files with their pins, all checked before any model loads."""
    pins: dict[str, dict[str, tuple[Path, CheckpointPin]]] = {}
    for name in args.evaluators:
        pins[name] = {}
        for role, path_flag, revision_flag, sha_flag, source in PINNED[name]:
            try:
                pin = CheckpointPin(
                    source=source,
                    revision=_value(args, revision_flag),
                    sha256=_value(args, sha_flag),
                )
            except ValidationError:
                raise EvaluationError(
                    f"{sha_flag} must be 64 lowercase hex digits and {revision_flag} non-empty"
                ) from None
            pins[name][role] = (_value(args, path_flag), pin)
    for files in pins.values():
        for path, pin in files.values():
            verify_checkpoint(path, pin)
    return pins


def _evaluators(
    args: argparse.Namespace,
    tables: LabelTables,
    categories: GreenCategories,
    heads: CheXbertHeads | None,
) -> list[Evaluator]:
    evaluators: list[Evaluator] = []
    for name, files in _pins(args).items():
        path, pin = files["checkpoint"]
        if name == "chexbert":
            assert heads is not None
            bert_dir, bert_pin = files["bert"]
            model = LOADERS[name](path, bert_dir=bert_dir, heads=heads)
            labeler = CheXbertLabeler(
                model,
                tables,
                checkpoint=pin,
                auxiliary=(bert_pin,),
                config_sha256=heads.sha256,
            )
            evaluators.append(CheXbertEvaluator(labeler))
        elif name == "radgraph":
            bert_dir, bert_pin = files["bert"]
            model = LOADERS[name](path, bert_dir=bert_dir)
            evaluators.append(RadGraphEvaluator(model, checkpoint=pin, auxiliary=(bert_pin,)))
        else:
            model = LOADERS[name](path, batch_size=args.green_batch_size)
            evaluators.append(GreenEvaluator(model, categories, checkpoint=pin))
    return evaluators


def _input(file: ReportFile) -> dict[str, Any]:
    return {
        "sha256": file.sha256,
        "studies": len(file.texts),
        "header": file.header.model_dump(mode="json"),
    }


def _report(summary: dict[str, Any]) -> None:
    if summary["simulated"]:
        print("SIMULATED: stub models or scripted outputs; these scores are not results")
    arms, studies = summary["arms"], summary["studies"]
    print(f"studies scored: {studies} per arm ({', '.join(arms)})")
    for arm in arms:
        for name, counts in summary["counts"][arm].items():
            groups: dict[str, list[str]] = {}
            for key, total in counts.items():
                if key.count(".") > 1:  # per-label counts: in summary.json only
                    continue
                group, _, kind = key.rpartition(".")
                groups.setdefault(group, []).append(f"{kind.replace('_', ' ')} {total}")
            if not groups:
                print(f"{arm} {name}: studies scored {studies}")
            for group, parts in groups.items():
                print(f"{arm} {name}{' ' + group if group else ''}: {', '.join(parts)}")
    green = summary["green"]
    if green is not None:
        unparsed = ", ".join(f"{arm} {n} of {studies}" for arm, n in green["unparsed"].items())
        print(
            f"green unparsed: {unparsed}; "
            f"complete-case studies: {green['complete_case_studies']} of {studies}"
        )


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
        heads = (
            CheXbertHeads.from_file(args.chexbert_config, tables)
            if "chexbert" in args.evaluators
            else None
        )
        generated = [read_input(path, ReportKind.GENERATED) for path in args.generated]
        reference = read_input(args.reference, ReportKind.REFERENCE)
        pairs = pair_arms(generated, reference)
        evaluators = _evaluators(args, tables, categories, heads)
        scores = score_arms(pairs, evaluators)
        summary = summarize(scores, [e.info for e in evaluators], list(pairs))
        # scores of scripted outputs are not results, whatever scored them
        summary["simulated"] = summary["simulated"] or any(
            file.header.simulated is True for file in generated
        )
        summary["vocabulary"] = {"version": vocabulary.version, "sha256": vocabulary.sha256}
        summary["inputs"] = {
            "reference": _input(reference),
            "generated": {file.header.label: _input(file) for file in generated},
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
