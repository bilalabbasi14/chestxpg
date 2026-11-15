"""Per-study fingerprints of a run log, for the determinism check (spec v0.7 §6 step 3;
decision 0018): re-run PILOT studies at temperature 0 and compare the outputs.

A study's fingerprint is three SHA-256 hashes of canonical JSON:
- `report`: its final report (sentences, text, version, source and final-check results);
- `evidence`: its evidence record, in order;
- `calls`: its model calls, in the order they were logged, each by node, step, attempt, call
  ID, template, input hash, raw output, parsed output and status.

What a rerun cannot reproduce is left out: when a record was logged, the run ID, and each
call's latency, GPU seconds and token counts (the counts follow from the output).
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from chestxpg.tracing.reader import RunLog
from chestxpg.tracing.records import CallRecord

_CALL_FIELDS = (
    "node_id",
    "step",
    "attempt",
    "call_id",
    "template_id",
    "input_hash",
    "raw_output",
    "parsed_output",
    "status",
)


@dataclass(frozen=True)
class StudyFingerprint:
    report: str
    evidence: str
    calls: str


def _sha256(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _call(record: CallRecord) -> dict[str, Any]:
    dumped = record.model_dump(mode="json")
    return {name: dumped[name] for name in _CALL_FIELDS}


def study_fingerprints(run: RunLog) -> dict[str, StudyFingerprint]:
    """Each study's fingerprint, by study hash."""
    calls: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in run.calls:
        calls[record.study_hash].append(_call(record))
    out: dict[str, StudyFingerprint] = {}
    for study in run.studies:
        state = study.final_state
        report = state.report.model_dump(mode="json") if state.report is not None else None
        out[study.study_hash] = StudyFingerprint(
            report=_sha256(report),
            evidence=_sha256([e.model_dump(mode="json") for e in state.evidence]),
            calls=_sha256(calls[study.study_hash]),
        )
    return out


def identical_studies(
    earlier: Mapping[str, StudyFingerprint],
    later: Mapping[str, StudyFingerprint],
    study_hashes: Iterable[str],
) -> list[str]:
    """The given studies whose report, evidence and calls are identical in both runs; a study
    missing from either run is not identical."""
    return [h for h in study_hashes if h in earlier and h in later and earlier[h] == later[h]]
