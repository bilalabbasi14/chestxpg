"""Scoring report files (decision 0015; run by scripts/score_reports.py).

Inputs are report files (`chestxpg.data.report_files`): one generated file per arm, named by its
header's label ("D", "F1", ...), and one reference file. Every arm must hold exactly the
reference's studies, since the comparisons are paired (spec §11.1).

Outputs, in a directory outside the repository, never overwritten:
- `scores.jsonl`: one record per study, arm and evaluator (the arm and a `StudyScore`); studies
  in hash order, then arms in input order, then evaluators;
- `summary.json`: per arm, the summed counts and the measures left unscored; for GREEN, the
  unparsed count and rate per arm and the number of complete-case studies (parsed in every
  arm), on which the primary analysis is run; the evaluators with their pins; the inputs with
  their headers and hashes; the scores file's hash.
No output holds report text.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chestxpg.data.errors import DataFileError
from chestxpg.data.report_files import ReportFile, ReportKind, read_report_file
from chestxpg.evaluation.errors import EvaluationError
from chestxpg.evaluation.green import GREEN_NAME, TOTAL, UNPARSED
from chestxpg.evaluation.protocol import Evaluator, EvaluatorInfo, ReportPair, StudyScore

SCORES_FILE = "scores.jsonl"
SUMMARY_FILE = "summary.json"
OUTPUT_FILES = (SCORES_FILE, SUMMARY_FILE)
SCORES_SCHEMA = "chestxpg-scores-0.2"


@dataclass(frozen=True)
class ArmScore:
    arm: str
    score: StudyScore


def read_input(path: Path, kind: ReportKind) -> ReportFile:
    """A generated or a reference file; its header must say it is one. Raises
    `EvaluationError` naming the side and the line."""
    side = kind.value
    try:
        read = read_report_file(path, side)
    except DataFileError as error:
        raise EvaluationError(str(error)) from None
    if read.header.kind is not kind:
        raise EvaluationError(f"{side}: the file holds {read.header.kind.value} reports")
    return read


def pair_arms(
    generated: Sequence[ReportFile], reference: ReportFile
) -> dict[str, list[ReportPair]]:
    """Per arm label, in input order, one pair per study in study-hash order."""
    pairs: dict[str, list[ReportPair]] = {}
    for file in generated:
        label = file.header.label
        if label in pairs:
            raise EvaluationError(f"two generated files are labelled {label!r}")
        only_generated = file.texts.keys() - reference.texts.keys()
        only_reference = reference.texts.keys() - file.texts.keys()
        if only_generated or only_reference:
            raise EvaluationError(
                f"{label}: {len(only_generated)} generated reports have no reference and "
                f"{len(only_reference)} reference reports have no generated report"
            )
        pairs[label] = [
            ReportPair(study_hash=s, generated=file.texts[s], reference=reference.texts[s])
            for s in sorted(file.texts)
        ]
    return pairs


def score_arms(
    pairs_by_arm: Mapping[str, Sequence[ReportPair]], evaluators: Sequence[Evaluator]
) -> list[ArmScore]:
    """Every evaluator on every arm, one batch each; ordered by study, arm, then evaluator."""
    scored: dict[str, list[list[StudyScore]]] = {}
    for arm, pairs in pairs_by_arm.items():
        scored[arm] = []
        for evaluator in evaluators:
            scores = evaluator.score(pairs)
            if [s.study_hash for s in scores] != [p.study_hash for p in pairs]:
                raise EvaluationError(f"{evaluator.info.name} did not score the pairs in order")
            scored[arm].append(scores)
    studies = len(next(iter(pairs_by_arm.values()), []))
    return [
        ArmScore(arm=arm, score=scores[n])
        for n in range(studies)
        for arm, per_evaluator in scored.items()
        for scores in per_evaluator
    ]


def summarize(
    scores: Sequence[ArmScore], infos: Sequence[EvaluatorInfo], arms: Sequence[str]
) -> dict[str, Any]:
    """Per arm and evaluator: the total of each count measure (integers; float measures are
    scores and are not summed) and, per measure, the number of studies it is None for. For
    GREEN: unparsed outputs per arm, their rate, and the complete-case study count."""
    counts: dict[str, dict[str, dict[str, int]]] = {}
    not_scored: dict[str, dict[str, dict[str, int]]] = {}
    for arm in arms:
        counts[arm], not_scored[arm] = {}, {}
        for info in infos:
            own = [a.score for a in scores if a.arm == arm and a.score.evaluator == info.name]
            keys = list(dict.fromkeys(k for s in own for k in s.measures))
            values = {k: [s.measures.get(k) for s in own] for k in keys}
            counts[arm][info.name] = {
                k: sum(v for v in vs if isinstance(v, int))
                for k, vs in values.items()
                if not any(isinstance(v, float) for v in vs)
            }
            not_scored[arm][info.name] = {
                k: n for k, vs in values.items() if (n := sum(v is None for v in vs))
            }
    studies = len({a.score.study_hash for a in scores})
    return {
        "schema": SCORES_SCHEMA,
        "simulated": any(info.simulated for info in infos),
        "arms": list(arms),
        "studies": studies,
        "evaluators": [info.model_dump(mode="json") for info in infos],
        "counts": counts,
        "not_scored": not_scored,
        "green": _green(scores, arms, studies)
        if any(i.name == GREEN_NAME for i in infos)
        else None,
    }


def _green(scores: Sequence[ArmScore], arms: Sequence[str], studies: int) -> dict[str, Any]:
    """Unparsed outputs have no counts (never zero); the primary analysis uses the studies
    parsed in every arm (decision 0015)."""
    green = [a for a in scores if a.score.evaluator == GREEN_NAME]
    unparsed = {
        arm: sum(a.score.measures.get(UNPARSED) == 1 for a in green if a.arm == arm) for arm in arms
    }
    parsed_by_study: dict[str, set[str]] = {}
    for a in green:
        if a.score.measures.get(TOTAL) is not None:
            parsed_by_study.setdefault(a.score.study_hash, set()).add(a.arm)
    return {
        "unparsed": unparsed,
        "unparsed_rate": {arm: unparsed[arm] / studies if studies else 0.0 for arm in arms},
        "complete_case_studies": sum(set(arms) <= parsed for parsed in parsed_by_study.values()),
    }


def refuse_existing(out_dir: Path) -> None:
    """Raise `EvaluationError` if any output file already exists (never overwritten)."""
    existing = [name for name in OUTPUT_FILES if (out_dir / name).exists()]
    if existing:
        raise EvaluationError(f"output files already exist: {existing}")


def write_outputs(
    out_dir: Path, scores: Sequence[ArmScore], summary: dict[str, Any]
) -> dict[str, Any]:
    """Write both outputs, the same bytes on every platform; returns the summary as written,
    with the scores file's SHA-256."""
    refuse_existing(out_dir)
    lines = [
        json.dumps({"arm": a.arm, **a.score.model_dump(mode="json")}, ensure_ascii=False)
        for a in scores
    ]
    scores_bytes = ("\n".join(lines) + "\n").encode("utf-8")
    written = {**summary, "outputs": {SCORES_FILE: hashlib.sha256(scores_bytes).hexdigest()}}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / SCORES_FILE).write_bytes(scores_bytes)
    summary_text = json.dumps(written, ensure_ascii=False, indent=2) + "\n"
    (out_dir / SUMMARY_FILE).write_bytes(summary_text.encode("utf-8"))
    return written
