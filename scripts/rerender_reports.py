"""Re-render arm D's final reports with the second lexicon, for the lexicon-swap sensitivity
analysis (spec v0.8 §11.6 item 10; V7-11; pre-registration A-0 v1.0 §7.6; decision 0027).

    uv run python scripts/rerender_reports.py --run <arm-D run> [--run <its continuation>] \\
        --out <file.jsonl> [--second config/lexicon_second.yaml]

For every study, the final report's sentences are rendered again from the logged final
evidence, through the same renderer, with the second lexicon in place of the vocabulary's: only
the wording changes, and no model is called. A sentence keeps its place, kind, region and cited
entries; the final check's repairs (removed unsupported negatives, added limitation sentences)
are kept, because sentences are matched to the renderer's plan by what they cite.

The check that makes the swap trustworthy: the same procedure with the vocabulary's own lexicon
must give back every logged final report exactly. If one study does not, nothing is written.

Output: a report file (the `--generated` input of scripts/score_reports.py), labelled arm D,
whose header names the lexicon and its SHA-256. It holds dataset-derived text, so --out must be
outside the repository; it is never overwritten. The screen shows counts only.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from chestxpg.data import DataFileError
from chestxpg.data.hashing import file_sha256
from chestxpg.data.report_files import (
    MACHINE_GENERATED_NOTICE,
    ReportFileHeader,
    ReportKind,
    write_report_file,
)
from chestxpg.enums import Arm
from chestxpg.executor.runners import plan_report
from chestxpg.state import ReportSentence, SentenceKind, State
from chestxpg.tracing import BACKEND_KIND, BackendKind, RunLogError, load_run
from chestxpg.vocab import Vocabulary, VocabularyError, load_lexicon, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
DEFAULT_SECOND = REPO_ROOT / "config" / "lexicon_second.yaml"


class Refused(Exception):
    """Nothing is written; the message names no study."""


SentenceKey = tuple[SentenceKind, tuple[str, ...], str | None, str]


def _key(sentence: ReportSentence) -> SentenceKey:
    return (sentence.kind, tuple(sentence.entry_ids), sentence.region, sentence.text)


def rerender(state: State, first: Vocabulary, other: Vocabulary) -> str | None:
    """The final report of `state` in `other`'s lexicon, or None if its sentences cannot all be
    matched to the plan rendered with `first` (the lexicon the run wrote with)."""
    report = state.report
    if report is None:
        return None
    planned, swapped = plan_report(state, first), plan_report(state, other)
    if len(planned) != len(swapped):
        return None
    mapping: dict[SentenceKey, str] = {}
    for a, b in zip(planned, swapped, strict=True):
        if (a.kind, a.entry_ids, a.region) != (b.kind, b.entry_ids, b.region):
            return None
        mapping[_key(a)] = b.text
    texts = []
    for sentence in report.sentences:
        if _key(sentence) in mapping:
            texts.append(mapping[_key(sentence)])
        elif sentence.kind is SentenceKind.LIMITATION and sentence.region is not None:
            # added by the final check's coverage repair: the region's limitation sentence,
            # which the lexicon does not word
            if first.limitation_sentence(sentence.region) != sentence.text:
                return None
            texts.append(other.limitation_sentence(sentence.region))
        else:
            return None
    if " ".join(s.text for s in report.sentences) != report.text:
        return None
    return " ".join(texts)


def rerender_runs(
    run_dirs: Sequence[Path], vocabulary: Vocabulary, other: Vocabulary
) -> tuple[dict[str, str], dict[str, object]]:
    """The re-rendered texts by study hash, and provenance for the header. Raises `Refused`."""
    texts: dict[str, str] = {}
    runs = []
    for run_dir in run_dirs:
        try:
            run = load_run(run_dir)
        except RunLogError:
            raise Refused("--run: not a run log") from None
        if run.problems:
            raise Refused(f"--run: the run log has {len(run.problems)} problems")
        if run.manifest.arm is not Arm.D:
            raise Refused("--run: not an arm-D run")
        if run.manifest.vocabulary_sha256 != vocabulary.sha256:
            raise Refused("--run: the run used another vocabulary")
        runs.append(run)
        for record in run.studies:
            if record.study_hash in texts:
                raise Refused("a study appears twice across the runs")
            state = record.final_state
            same = rerender(state, vocabulary, vocabulary)
            if state.report is None or same != state.report.text:
                raise Refused(
                    "the first lexicon does not reproduce a logged report: the swap would "
                    "not change wording only"
                )
            swapped = rerender(state, vocabulary, other)
            if swapped is None:
                raise Refused("a report's sentences cannot be matched to the renderer's plan")
            texts[record.study_hash] = swapped
    if not texts:
        raise Refused("--run: no studies")
    if len({(r.manifest.graph_sha256, r.manifest.split) for r in runs}) != 1:
        raise Refused("--run: the runs differ in graph or split")
    first = runs[0].manifest
    return texts, {
        "run_id": first.run_id,
        "runs": len(runs),
        "arm": first.arm.value,
        "split": first.split.value,
        "graph_id": first.graph_id,
        "graph_sha256": first.graph_sha256,
        "vocabulary_sha256": first.vocabulary_sha256,
        "code_version": first.code_version,
        "empty_reports": sum(text == "" for text in texts.values()),
        "simulated": {BackendKind.SCRIPTED.value: True, BackendKind.MODEL.value: False}.get(
            str(first.config.get(BACKEND_KIND))
        ),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Re-render arm D's reports, second lexicon.")
    parser.add_argument("--run", type=Path, action="append", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--second", type=Path, default=DEFAULT_SECOND)
    parser.add_argument("--vocabulary", type=Path, default=DEFAULT_VOCABULARY)
    args = parser.parse_args(argv)
    if args.out.resolve().is_relative_to(REPO_ROOT.resolve()):
        print("error: --out is inside the repository; reports live outside it", file=sys.stderr)
        return 2
    try:
        vocabulary = load_vocabulary(args.vocabulary)
        other = vocabulary.with_lexicon(load_lexicon(args.second))
        texts, source = rerender_runs(args.run, vocabulary, other)
        simulated = source.pop("simulated", None)
        header = ReportFileHeader(
            kind=ReportKind.GENERATED,
            label=Arm.D.value,
            machine_generated=True,
            notice=MACHINE_GENERATED_NOTICE,
            simulated=simulated if isinstance(simulated, bool) else None,
            studies=len(texts),
            source={
                **{k: v for k, v in source.items() if isinstance(v, str | int | bool) or v is None},
                "lexicon": args.second.name,
                "lexicon_sha256": file_sha256(args.second),
            },
        )
        write_report_file(args.out, header, texts)
    except (Refused, VocabularyError, DataFileError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(
        f"re-rendered {len(texts)} reports with the second lexicon; empty {source['empty_reports']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
