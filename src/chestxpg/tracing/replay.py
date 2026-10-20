"""Replay of per-step trace records (spec §12.3; decision 0013).

A study's state is rebuilt from its final attempt: the logged initial state of that
attempt's `study_start` record, then its `node` deltas in order, then the study's
`study_end` delta. Replaying must reproduce the logged final state exactly.
"""

from collections.abc import Sequence

from chestxpg.state.models import State
from chestxpg.tracing.deltas import apply_delta
from chestxpg.tracing.errors import TracingError
from chestxpg.tracing.records import StepKind, StepRecord


def replay(initial: State, steps: Sequence[StepRecord]) -> State:
    """`initial` with the deltas of `steps` (node and study_end records) applied in order.
    Raises `TracingError("replay_mismatch")` when a delta does not fit the state."""
    state = initial
    for record in steps:
        if record.kind is StepKind.STUDY_START:
            raise TracingError("replay_mismatch", "a study_start record inside a replay")
        state = apply_delta(state, record.delta)
    return state


def replay_study(steps: Sequence[StepRecord], study_hash: str) -> State:
    """The final state of `study_hash` rebuilt from its step records (records of other
    studies are ignored). Raises `TracingError`: `steps_incomplete` (no records, or the final
    attempt has no study_start, or the study no study_end), `steps_ambiguous` (more than one
    study_start per attempt or study_end per study), `replay_mismatch`."""
    own = [s for s in steps if s.study_hash == study_hash]
    if not own:
        raise TracingError("steps_incomplete", f"no step records for study {study_hash[:16]}")
    attempt = max(s.attempt for s in own)
    starts = [s for s in own if s.attempt == attempt and s.kind is StepKind.STUDY_START]
    ends = [s for s in own if s.kind is StepKind.STUDY_END]
    if len(starts) > 1 or len(ends) > 1:
        raise TracingError(
            "steps_ambiguous", f"repeated study_start or study_end, attempt {attempt}"
        )
    if not starts or not ends or ends[0].attempt != attempt:
        raise TracingError(
            "steps_incomplete", f"attempt {attempt} lacks its study_start or the study_end"
        )
    initial = starts[0].initial_state
    assert initial is not None  # StepRecord's validator
    nodes = [s for s in own if s.attempt == attempt and s.kind is StepKind.NODE]
    return replay(initial, [*nodes, ends[0]])
