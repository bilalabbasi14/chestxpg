"""Study playback data: step records joined to their calls and decisions, with the state
replayed after each step (spec §12.3; decision 0013). Replay uses the tracing module's
`apply_delta` and `replay_study`; nothing is rebuilt here."""

from collections import defaultdict

from chestxpg.state import State
from chestxpg.tracing import (
    CallRecord,
    DecisionRecord,
    RunLog,
    StepKind,
    StepRecord,
    StudyRecord,
    TracingError,
    apply_delta,
    replay_study,
)
from chestxpg.webapi.models import StepView, StudySteps

NO_STEPS_FILE = (
    "This run has no steps.jsonl (log schema 1): playback can show only the path and the "
    "final state."
)
NO_STUDY_STEPS = "This run has step records, but none for this study."


def _join_calls(
    steps: list[StepRecord], calls: list[CallRecord]
) -> tuple[dict[int, list[CallRecord]], list[CallRecord]]:
    """Calls by step-record index: the node record with the call's attempt, step and node."""
    nodes = {(s.attempt, s.step): i for i, s in enumerate(steps) if s.kind is StepKind.NODE}
    joined: dict[int, list[CallRecord]] = defaultdict(list)
    unjoined: list[CallRecord] = []
    for call in calls:
        index = None if call.attempt is None else nodes.get((call.attempt, call.step))
        if index is None or steps[index].node_id != call.node_id:
            unjoined.append(call)
        else:
            joined[index].append(call)
    return joined, unjoined


def _join_decisions(
    steps: list[StepRecord], decisions: list[DecisionRecord]
) -> tuple[dict[int, list[DecisionRecord]], list[DecisionRecord]]:
    """Decisions by step-record index: the node record with the decision's attempt, step and
    DECIDE node. A decision logged without `attempt` (older logs) takes the next node record,
    in log order, with its step and node: both files are written in execution order, so a
    rerun's repeated steps are told apart by position. A decision with an attempt never
    falls back."""
    keyed = {
        (s.attempt, s.step, s.node_id): i for i, s in enumerate(steps) if s.kind is StepKind.NODE
    }
    nodes = [i for i, s in enumerate(steps) if s.kind is StepKind.NODE]
    joined: dict[int, list[DecisionRecord]] = defaultdict(list)
    unjoined: list[DecisionRecord] = []
    position = 0
    for decision in decisions:
        if decision.attempt is not None:
            index = keyed.get((decision.attempt, decision.step, decision.decision_node))
            if index is None:
                unjoined.append(decision)
            else:
                joined[index].append(decision)
            continue
        match = next(
            (
                k
                for k in range(position, len(nodes))
                if (steps[nodes[k]].step, steps[nodes[k]].node_id)
                == (decision.step, decision.decision_node)
            ),
            None,
        )
        if match is None:
            unjoined.append(decision)
        else:
            joined[nodes[match]].append(decision)
            position = match + 1
    return joined, unjoined


def _replayed(steps: list[StepRecord]) -> tuple[list[State | None], str | None]:
    """The state after each record: an attempt starts from its study_start's logged state;
    study_end applies to the final attempt's last state (it is logged after it)."""
    states: list[State | None] = []
    current: State | None = None
    error: str | None = None
    for record in steps:
        if error is None:
            try:
                if record.kind is StepKind.STUDY_START:
                    current = record.initial_state
                elif current is None:
                    raise TracingError("replay_mismatch", "a delta before any study_start")
                else:
                    current = apply_delta(current, record.delta)
            except TracingError as e:
                error, current = str(e), None
        states.append(current if error is None else None)
    return states, error


def study_steps(run_name: str, run: RunLog, study: StudyRecord) -> StudySteps:
    if run.steps is None:
        return StudySteps(
            run=run_name, study_hash=study.study_hash, available=False, note=NO_STEPS_FILE
        )
    steps = [s for s in run.steps if s.study_hash == study.study_hash]
    if not steps:
        return StudySteps(
            run=run_name, study_hash=study.study_hash, available=False, note=NO_STUDY_STEPS
        )
    calls, unjoined_calls = _join_calls(
        steps, [c for c in run.calls if c.study_hash == study.study_hash]
    )
    decisions, unjoined_decisions = _join_decisions(
        steps, [d for d in run.decisions if d.study_hash == study.study_hash]
    )
    states, error = _replayed(steps)
    try:
        matches: bool | None = replay_study(steps, study.study_hash) == study.final_state
    except TracingError as e:
        matches, error = False, error or str(e)
    return StudySteps(
        run=run_name,
        study_hash=study.study_hash,
        available=True,
        final_attempt=max(s.attempt for s in steps),
        replay_matches_final=matches,
        replay_error=error,
        steps=[
            StepView(
                record=record,
                calls=calls.get(i, []),
                decisions=decisions.get(i, []),
                state_after=states[i],
            )
            for i, record in enumerate(steps)
        ],
        unjoined_calls=unjoined_calls,
        unjoined_decisions=unjoined_decisions,
    )
