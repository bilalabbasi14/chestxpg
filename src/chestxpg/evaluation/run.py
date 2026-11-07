"""Scoring report files (decision 0015; run by scripts/score_reports.py).

Input: one JSON Lines file per side, one study per line:
{"study_hash": "<64 lowercase hex digits>", "text": "<Findings text>"}. Readers are strict,
and errors name the side and the line, never a value.

Outputs, in a directory outside the repository, never overwritten:
- `scores.jsonl`: one `StudyScore` per study and evaluator, studies in hash order;
- `summary.json`: counts, the evaluators with their pins, input and output hashes.
No output holds report text.
"""

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chestxpg.evaluation.errors import EvaluationError
from chestxpg.evaluation.protocol import (
    STUDY_HASH_PATTERN,
    Evaluator,
    EvaluatorInfo,
    ReportPair,
    StudyScore,
)

SCORES_FILE = "scores.jsonl"
SUMMARY_FILE = "summary.json"
OUTPUT_FILES = (SCORES_FILE, SUMMARY_FILE)
SCORES_SCHEMA = "chestxpg-scores-0.1"

_STUDY_HASH = re.compile(STUDY_HASH_PATTERN)
_KEYS = {"study_hash", "text"}


@dataclass(frozen=True)
class Reports:
    texts: dict[str, str]  # study hash -> text, in file order
    sha256: str  # of the bytes the texts were read from


def read_reports(path: Path, side: str) -> Reports:
    """One side's JSON Lines file, read once. A byte order mark is ignored. Raises
    `EvaluationError` naming `side` and the line."""
    try:
        raw_bytes = path.read_bytes()
    except FileNotFoundError:
        raise EvaluationError(f"{side}: file not found") from None
    except OSError as error:
        raise EvaluationError(f"{side}: cannot be read ({type(error).__name__})") from None
    try:
        content = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise EvaluationError(f"{side}: not UTF-8") from None
    # Lines end at "\n" only (an optional "\r" before it is dropped): JSON text may hold other
    # line separators, such as U+2028, unescaped.
    lines = content.split("\n")
    if lines[-1] == "":
        lines.pop()
    texts: dict[str, str] = {}
    first_line: dict[str, int] = {}
    for number, raw in enumerate(lines, start=1):
        line = raw.removesuffix("\r")
        where = f"{side}: line {number}"
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            raise EvaluationError(f"{where}: not JSON") from None
        if not isinstance(record, dict):
            raise EvaluationError(f"{where}: not a JSON object")
        if set(record) != _KEYS:
            raise EvaluationError(f"{where}: needs exactly the keys study_hash and text")
        study, text = record["study_hash"], record["text"]
        if not isinstance(study, str) or not _STUDY_HASH.fullmatch(study):
            raise EvaluationError(f"{where}: study_hash is not 64 lowercase hex digits")
        if not isinstance(text, str):
            raise EvaluationError(f"{where}: text is not a string")
        if study in first_line:
            raise EvaluationError(f"{where}: study_hash repeats line {first_line[study]}")
        first_line[study] = number
        texts[study] = text
    if not texts:
        raise EvaluationError(f"{side}: no studies")
    return Reports(texts=texts, sha256=hashlib.sha256(raw_bytes).hexdigest())


def pair_reports(generated: dict[str, str], reference: dict[str, str]) -> list[ReportPair]:
    """One pair per study, in study-hash order. Both sides must hold the same studies."""
    only_generated = generated.keys() - reference.keys()
    only_reference = reference.keys() - generated.keys()
    if only_generated or only_reference:
        raise EvaluationError(
            f"{len(only_generated)} generated reports have no reference and "
            f"{len(only_reference)} reference reports have no generated report"
        )
    return [
        ReportPair(study_hash=s, generated=generated[s], reference=reference[s])
        for s in sorted(generated)
    ]


def score_pairs(pairs: Sequence[ReportPair], evaluators: Sequence[Evaluator]) -> list[StudyScore]:
    """Every evaluator on every pair, as one batch each; ordered by study, then evaluator."""
    by_evaluator = []
    for evaluator in evaluators:
        scores = evaluator.score(pairs)
        if [s.study_hash for s in scores] != [p.study_hash for p in pairs]:
            raise EvaluationError(f"{evaluator.info.name} did not score the pairs in order")
        by_evaluator.append(scores)
    return [scores[n] for n in range(len(pairs)) for scores in by_evaluator]


def summarize(scores: Sequence[StudyScore], infos: Sequence[EvaluatorInfo]) -> dict[str, Any]:
    """Per evaluator: the total of each count measure (integers; float measures are scores and
    are not summed), and per measure the number of studies it is None for."""
    counts: dict[str, dict[str, int]] = {}
    not_scored: dict[str, dict[str, int]] = {}
    for info in infos:
        own = [s for s in scores if s.evaluator == info.name]
        keys = list(dict.fromkeys(k for s in own for k in s.measures))
        values = {k: [s.measures.get(k) for s in own] for k in keys}
        counts[info.name] = {
            k: sum(v for v in vs if isinstance(v, int))
            for k, vs in values.items()
            if not any(isinstance(v, float) for v in vs)
        }
        not_scored[info.name] = {
            k: n for k, vs in values.items() if (n := sum(v is None for v in vs))
        }
    return {
        "schema": SCORES_SCHEMA,
        "simulated": any(info.simulated for info in infos),
        "studies": len({s.study_hash for s in scores}),
        "evaluators": [info.model_dump(mode="json") for info in infos],
        "counts": counts,
        "not_scored": not_scored,
    }


def refuse_existing(out_dir: Path) -> None:
    """Raise `EvaluationError` if any output file already exists (never overwritten)."""
    existing = [name for name in OUTPUT_FILES if (out_dir / name).exists()]
    if existing:
        raise EvaluationError(f"output files already exist: {existing}")


def write_outputs(
    out_dir: Path, scores: Sequence[StudyScore], summary: dict[str, Any]
) -> dict[str, Any]:
    """Write both outputs, the same bytes on every platform; returns the summary as written,
    with the scores file's SHA-256."""
    refuse_existing(out_dir)
    lines = [json.dumps(s.model_dump(mode="json"), ensure_ascii=False) for s in scores]
    scores_bytes = ("\n".join(lines) + "\n").encode("utf-8")
    written = {**summary, "outputs": {SCORES_FILE: hashlib.sha256(scores_bytes).hexdigest()}}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / SCORES_FILE).write_bytes(scores_bytes)
    summary_text = json.dumps(written, ensure_ascii=False, indent=2) + "\n"
    (out_dir / SUMMARY_FILE).write_bytes(summary_text.encode("utf-8"))
    return written
