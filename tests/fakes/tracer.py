"""In-memory tracer (the JSONL writer is Phase 2)."""

from chestxpg.tracing import CallRecord, DecisionRecord, StudyRecord


class InMemoryTracer:
    def __init__(self) -> None:
        self.calls: list[CallRecord] = []
        self.decisions: list[DecisionRecord] = []
        self.studies: list[StudyRecord] = []

    def log_call(self, record: CallRecord) -> None:
        self.calls.append(record)

    def log_study(self, record: StudyRecord) -> None:
        self.studies.append(record)

    def log_decision(self, record: DecisionRecord) -> None:
        self.decisions.append(record)
