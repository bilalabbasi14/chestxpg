"""JSONL run logs (spec §12.3, §12.4; decision 0011).

A run directory holds `manifest.json` and one JSONL file per record type
(`calls.jsonl`, `decisions.jsonl`, `studies.jsonl`, and from log schema 2 `steps.jsonl`,
decision 0013). Each line is one record: JSON with
sorted keys, UTF-8, LF, flushed as soon as it is written, so a crash leaves only complete
lines (plus at most a truncated last line, which the reader reports). Run directories hold
dataset-derived text (§13 item 4) and never go into the repository.
"""

import json
import os
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import BinaryIO, Literal, Protocol, runtime_checkable

from pydantic import BaseModel

from chestxpg.graph.io import canonical_bytes, write_atomic
from chestxpg.tracing.errors import TracingError
from chestxpg.tracing.records import (
    UNKNOWN,
    CallRecord,
    DecisionRecord,
    RunManifest,
    StepRecord,
    StudyRecord,
)

MANIFEST_FILE = "manifest.json"
RECORD_FILES: dict[str, str] = {
    "call": "calls.jsonl",
    "decision": "decisions.jsonl",
    "study": "studies.jsonl",
    "step": "steps.jsonl",
}
# §4.1: logs carry the hashed study ID only. 64 hex digits are required, the shape of the
# HMAC-SHA256 made at data loading (M0); the tracer never hashes (decisions 0011, 0014).
STUDY_HASH = re.compile(r"[0-9a-f]{64}")

Clock = Callable[[], str]


def utc_now() -> str:
    """The default clock: UTC, ISO 8601, millisecond precision."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def encode_line(record: BaseModel) -> bytes:
    """One JSONL line: sorted keys, compact separators, UTF-8, LF."""
    data = record.model_dump(mode="json")
    text = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return (text + "\n").encode("utf-8")


class Tracer(Protocol):
    def log_call(self, record: CallRecord) -> None: ...

    def log_study(self, record: StudyRecord) -> None: ...

    def log_decision(self, record: DecisionRecord) -> None: ...


@runtime_checkable
class StepTracer(Tracer, Protocol):
    """A tracer that also takes per-step records (decision 0013). The method is optional:
    the executor sends step records only to a tracer that has it."""

    def log_step(self, record: StepRecord) -> None: ...


class JsonlWriter:
    """Appends one JSON object per line to `path`, flushing after every line."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file: BinaryIO | None = None
        self._closed = False

    def write(self, record: BaseModel) -> None:
        if self._closed:
            raise TracingError("writer_closed", f"{self.path.name} is closed")
        if self._file is None:
            self._file = self.path.open("ab")
        self._file.write(encode_line(record))
        self._file.flush()

    def close(self) -> None:
        """Flush to disk and close; closing twice is a no-op."""
        if self._file is not None and not self._closed:
            self._file.flush()
            os.fsync(self._file.fileno())
            self._file.close()
        self._closed = True


class JsonlTracer(StepTracer):
    """Writes per-call, per-study, per-decision and per-step JSONL files and the run manifest under
    `out_dir`, one directory per run.

    Refuses a non-empty `out_dir`. `manifest` (from `RunManifest.for_run`) is written at once
    with `started_at`; `close()` adds `ended_at`. Without it (the Phase 0 call
    `JsonlTracer(out_dir)`), a manifest is derived from the first call or study record, with
    no config, code version or node types. `clock` returns ISO 8601 timestamps; inject one
    for deterministic logs. Rejects study IDs that are not SHA-256 hex digests (§4.1).
    """

    def __init__(
        self,
        out_dir: Path,
        *,
        manifest: RunManifest | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.out_dir = out_dir
        self._clock = clock or utc_now
        if out_dir.exists() and any(out_dir.iterdir()):
            raise TracingError("run_dir_not_empty", f"{out_dir} already holds files")
        out_dir.mkdir(parents=True, exist_ok=True)
        self._started_at = self._clock()
        self._manifest: RunManifest | None = None
        if manifest is not None:
            self._set_manifest(manifest.model_copy(update={"started_at": self._started_at}))
        self._writers = {kind: JsonlWriter(out_dir / name) for kind, name in RECORD_FILES.items()}
        self._closed = False

    def log_call(self, record: CallRecord) -> None:
        self._log("call", record)

    def log_study(self, record: StudyRecord) -> None:
        self._log("study", record)

    def log_decision(self, record: DecisionRecord) -> None:
        self._log("decision", record)

    def log_step(self, record: StepRecord) -> None:
        self._log("step", record)

    def close(self) -> None:
        """Close every file and record `ended_at`; closing twice is a no-op."""
        if self._closed:
            return
        for writer in self._writers.values():
            writer.close()
        if self._manifest is not None:
            self._set_manifest(self._manifest.model_copy(update={"ended_at": self._clock()}))
        self._closed = True

    def __enter__(self) -> "JsonlTracer":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> Literal[False]:
        self.close()
        return False

    def _log(
        self, kind: str, record: CallRecord | StudyRecord | DecisionRecord | StepRecord
    ) -> None:
        if self._closed:
            raise TracingError("writer_closed", "the tracer is closed")
        if not STUDY_HASH.fullmatch(record.study_hash):
            raise TracingError(
                "study_id_not_hashed",
                f"study_hash {record.study_hash[:16]!r}... is not 64 hex digits (§4.1)",
            )
        if self._manifest is None and isinstance(record, CallRecord | StudyRecord):
            self._set_manifest(_derived_manifest(record, self._started_at))
        self._writers[kind].write(record.model_copy(update={"logged_at": self._clock()}))

    def _set_manifest(self, manifest: RunManifest) -> None:
        self._manifest = manifest
        write_atomic(
            self.out_dir / MANIFEST_FILE, canonical_bytes(manifest.model_dump(mode="json"))
        )


def _derived_manifest(record: CallRecord | StudyRecord, started_at: str) -> RunManifest:
    """A manifest from the first record, when the caller gave none (Phase 0 constructor)."""
    graph_hash = record.graph_hash if isinstance(record, CallRecord) else UNKNOWN
    vocabulary_hash = record.vocabulary_hash if isinstance(record, CallRecord) else UNKNOWN
    return RunManifest(
        run_id=record.run_id,
        arm=record.arm,
        split=record.split,
        graph_id=record.graph_id,
        graph_sha256=graph_hash,
        vocabulary_sha256=vocabulary_hash,
        started_at=started_at,
    )
