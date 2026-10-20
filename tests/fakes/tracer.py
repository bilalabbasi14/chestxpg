"""In-memory tracers. `InMemoryTracer` has only the three `Tracer` methods;
`StepRecordingTracer` also takes the optional step records (decision 0013)."""

from chestxpg.graph.io import canonical_bytes
from chestxpg.tracing import CallRecord, DecisionRecord, StepRecord, StudyRecord, replay_study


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


class StepRecordingTracer(InMemoryTracer):
    def __init__(self) -> None:
        super().__init__()
        self.steps: list[StepRecord] = []

    def log_step(self, record: StepRecord) -> None:
        self.steps.append(record)


def assert_replays(steps: list[StepRecord], studies: list[StudyRecord]) -> None:
    """Decision 0013: replaying a study's step records reproduces its logged final state
    exactly (model equality and identical canonical JSON). A mismatch means the deltas are
    incomplete: fix the deltas, never this check."""
    assert studies, "no study records"
    for study in studies:
        replayed = replay_study(steps, study.study_hash)
        assert replayed == study.final_state
        assert canonical_bytes(replayed.model_dump(mode="json")) == canonical_bytes(
            study.final_state.model_dump(mode="json")
        )
