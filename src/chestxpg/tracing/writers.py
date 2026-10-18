"""JSONL log writers (spec §12.3)."""

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from chestxpg.tracing.records import CallRecord, DecisionRecord, StudyRecord


class Tracer(Protocol):
    def log_call(self, record: CallRecord) -> None: ...

    def log_study(self, record: StudyRecord) -> None: ...

    def log_decision(self, record: DecisionRecord) -> None: ...


class JsonlWriter:
    """Appends one JSON object per line to `path`."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def write(self, record: BaseModel) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError


class JsonlTracer(Tracer):
    """Writes per-call, per-study and per-decision JSONL files under `out_dir`."""

    def __init__(self, out_dir: Path) -> None:
        self.out_dir = out_dir

    def log_call(self, record: CallRecord) -> None:
        raise NotImplementedError

    def log_study(self, record: StudyRecord) -> None:
        raise NotImplementedError

    def log_decision(self, record: DecisionRecord) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError
