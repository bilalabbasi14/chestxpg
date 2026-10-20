"""Per-step records: the model, `steps.jsonl`, reading old and new runs, and replay
(spec §12.3; decision 0013)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from chestxpg.enums import FailureCode, Outcome, RegionStatus
from chestxpg.state import FailureRecord, PathStep, RegionState, Report, State
from chestxpg.tracing import (
    LOG_SCHEMA,
    JsonlTracer,
    RunLogError,
    StateDelta,
    StepKind,
    StepRecord,
    TracingError,
    diff_states,
    load_run,
    replay,
    replay_study,
)
from tests.unit.tracing.conftest import (
    RUN_ID,
    bare_state,
    call,
    decision,
    manifest,
    run_files,
    study,
    study_hash,
)

CAP = 20


# ---------------------------------------------------------------------------
# builders: a short synthetic study, recorded the way the executor records it
# ---------------------------------------------------------------------------


def _initial(name: str = "s1") -> State:
    state = bare_state(name)
    state.regions = {"pleura": RegionState(status=RegionStatus.PENDING)}
    return state


def _record(
    kind: StepKind, attempt: int, before: State, after: State, **overrides: Any
) -> StepRecord:
    path_step = after.path[-1] if kind is StepKind.NODE else None
    fields: dict[str, Any] = {
        "run_id": RUN_ID,
        "study_hash": after.study_id,
        "attempt": attempt,
        "kind": kind,
        "step": path_step.step
        if path_step
        else (0 if kind is StepKind.STUDY_START else len(after.path)),
        "node_id": path_step.node_id if path_step else None,
        "outcome": path_step.outcome if path_step else None,
        "calls_used": after.budget.calls_used,
        "budget_remaining": CAP - after.budget.calls_used,
        "delta": diff_states(before, after),
        "initial_state": after if kind is StepKind.STUDY_START else None,
    }
    fields.update(overrides)
    return StepRecord(**fields)


def _node(state: State, node_id: str, calls: int = 1) -> State:
    new = state.model_copy(deep=True)
    new.path = [*state.path, PathStep(step=len(state.path), node_id=node_id, outcome=Outcome.OK)]
    new.budget.calls_used += calls
    return new


def _attempt(attempt: int, initial: State, *, fail: bool = False) -> tuple[list[StepRecord], State]:
    """study_start, START, assess_pleura (region assessed); `fail` stops before END."""
    records = [_record(StepKind.STUDY_START, attempt, initial, initial)]
    start = _node(initial, "start", calls=0)
    records.append(_record(StepKind.NODE, attempt, initial, start))
    assessed = _node(start, "assess_pleura")
    assessed.regions["pleura"] = RegionState(status=RegionStatus.ASSESSED, n_calls=1)
    records.append(_record(StepKind.NODE, attempt, start, assessed))
    if fail:
        return records, assessed
    end = _node(assessed, "end", calls=0)
    records.append(_record(StepKind.NODE, attempt, assessed, end))
    return records, end


def _study_end(attempt: int, last: State, final: State) -> StepRecord:
    return _record(StepKind.STUDY_END, attempt, last, final)


def _rerun_study() -> tuple[list[StepRecord], State]:
    """Attempt 1 fails after assess_pleura; attempt 2 completes; study_end prepends the
    system_fail record (decision 0007)."""
    initial = _initial()
    first, _ = _attempt(1, initial, fail=True)
    second, last = _attempt(2, initial)
    final = last.model_copy(deep=True)
    final.failures = [
        FailureRecord(step=0, node_id=None, code=FailureCode.SYSTEM_FAIL, detail="x; rerun"),
        *final.failures,
    ]
    return [*first, *second, _study_end(2, last, final)], final


# ---------------------------------------------------------------------------
# the record
# ---------------------------------------------------------------------------


def test_record_type_schema_and_budget_fields() -> None:
    records, _ = _attempt(1, _initial())
    node = records[2]

    assert (node.record_type, node.log_schema) == ("step", LOG_SCHEMA)
    assert LOG_SCHEMA == 2
    assert (node.kind, node.step, node.node_id, node.outcome) == (
        StepKind.NODE,
        1,
        "assess_pleura",
        Outcome.OK,
    )
    assert (node.calls_used, node.budget_remaining) == (1, CAP - 1)


def test_study_start_carries_the_initial_state_and_nothing_else_does() -> None:
    initial = _initial()
    records, _ = _attempt(1, initial)

    assert records[0].initial_state == initial
    with pytest.raises(ValidationError):
        _record(StepKind.STUDY_START, 1, initial, initial, initial_state=None)
    with pytest.raises(ValidationError):
        records[1].model_validate({**records[1].model_dump(), "initial_state": initial})


def test_a_node_step_needs_its_node_and_path_step() -> None:
    initial = _initial()
    after = _node(initial, "start", calls=0)

    with pytest.raises(ValidationError):
        _record(StepKind.NODE, 1, initial, after, node_id=None)
    with pytest.raises(ValidationError):
        _record(StepKind.NODE, 1, initial, after, delta=StateDelta(budget=after.budget))
    with pytest.raises(ValidationError):
        _record(StepKind.NODE, 1, initial, after, step=5)  # not the path step's number


def test_attempts_count_from_one() -> None:
    initial = _initial()

    with pytest.raises(ValidationError):
        _record(StepKind.STUDY_START, 0, initial, initial)


# ---------------------------------------------------------------------------
# tracers
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_steps_round_trip_through_steps_jsonl(tmp_path: Path, clock: Callable[[], str]) -> None:
    records, final = _rerun_study()
    run_dir = tmp_path / "run"
    with JsonlTracer(run_dir, manifest=manifest(), clock=clock) as tracer:
        for record in records:
            tracer.log_step(record)
        tracer.log_study(study(final))

    run = load_run(run_dir)
    assert "steps.jsonl" in run_files(run_dir)
    assert run.steps is not None
    assert [s.model_copy(update={"logged_at": None}) for s in run.steps] == records
    assert all(s.logged_at is not None for s in run.steps)
    assert run.manifest.log_schema == 2


def test_jsonl_tracer_rejects_unhashed_study_ids_in_steps(
    tmp_path: Path, clock: Callable[[], str]
) -> None:
    state = _initial()
    state.study_id = "readable-id"
    with (
        JsonlTracer(tmp_path / "run", manifest=manifest(), clock=clock) as tracer,
        pytest.raises(TracingError) as exc,
    ):
        tracer.log_step(_record(StepKind.STUDY_START, 1, state, state))
    assert exc.value.code == "study_id_not_hashed"


def test_call_records_carry_the_attempt() -> None:
    assert call("s1").attempt is None  # older logs
    assert call("s1", attempt=2).attempt == 2


def test_decision_records_carry_the_attempt() -> None:
    assert decision("s1").attempt is None  # older logs
    assert decision("s1", attempt=2).attempt == 2
    with pytest.raises(ValidationError):
        decision("s1", attempt=0)


# ---------------------------------------------------------------------------
# reading old and new runs
# ---------------------------------------------------------------------------


def _v1_run(run_dir: Path, clock: Callable[[], str]) -> None:
    """A run written before step records: no steps.jsonl, log_schema 1 everywhere."""
    with JsonlTracer(run_dir, manifest=manifest(), clock=clock) as tracer:
        tracer.log_call(call("s1"))
        tracer.log_decision(decision("s1"))
        tracer.log_study(study(bare_state("s1")))
    for path in run_dir.iterdir():
        if path.suffix == ".jsonl":
            lines = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
            for line in lines:
                line["log_schema"] = 1
                line.pop("attempt", None)
            path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    data = json.loads((run_dir / "manifest.json").read_text("utf-8"))
    data["log_schema"] = 1
    (run_dir / "manifest.json").write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.integrity
def test_a_run_without_steps_reports_their_absence(
    tmp_path: Path, clock: Callable[[], str]
) -> None:
    _v1_run(tmp_path / "run", clock)

    run = load_run(tmp_path / "run")

    assert run.steps is None
    assert run.problems == []
    assert len(run.calls) == len(run.studies) == 1
    assert run.calls[0].log_schema == 1 and run.calls[0].attempt is None
    assert run.decisions[0].log_schema == 1 and run.decisions[0].attempt is None


def test_a_schema_1_step_line_is_unsupported(tmp_path: Path, clock: Callable[[], str]) -> None:
    run_dir = tmp_path / "run"
    initial = _initial()
    with JsonlTracer(run_dir, manifest=manifest(), clock=clock) as tracer:
        tracer.log_step(_record(StepKind.STUDY_START, 1, initial, initial))
    line = json.loads((run_dir / "steps.jsonl").read_text("utf-8"))
    line["log_schema"] = 1
    (run_dir / "steps.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")

    with pytest.raises(RunLogError) as exc:
        load_run(run_dir)
    assert (exc.value.code, exc.value.file) == ("schema_unsupported", "steps.jsonl")


# ---------------------------------------------------------------------------
# replay
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_replay_study_uses_the_final_attempt_and_study_end() -> None:
    records, final = _rerun_study()

    assert replay_study(records, study_hash("s1")) == final


@pytest.mark.integrity
def test_replay_applies_node_and_study_end_deltas_in_order() -> None:
    records, final = _rerun_study()
    second = [r for r in records if r.attempt == 2 and r.kind is not StepKind.STUDY_START]

    assert replay(_initial(), second) == final


def test_replay_ignores_other_studies() -> None:
    records, final = _rerun_study()
    other, other_final = _attempt(1, _initial("s2"))
    other.append(_study_end(1, other_final, other_final))

    assert replay_study([*other, *records], study_hash("s1")) == final
    assert replay_study([*other, *records], study_hash("s2")) == other_final


@pytest.mark.parametrize(
    "drop",
    [StepKind.STUDY_START, StepKind.STUDY_END],
    ids=["no_study_start", "no_study_end"],
)
def test_missing_start_or_end_is_incomplete(drop: StepKind) -> None:
    records, _ = _rerun_study()
    kept = [r for r in records if not (r.kind is drop and r.attempt == 2)]

    with pytest.raises(TracingError) as exc:
        replay_study(kept, study_hash("s1"))
    assert exc.value.code == "steps_incomplete"


def test_a_study_without_steps_is_incomplete() -> None:
    with pytest.raises(TracingError) as exc:
        replay_study([], study_hash("s1"))
    assert exc.value.code == "steps_incomplete"


def test_two_study_ends_are_ambiguous() -> None:
    records, _ = _rerun_study()

    with pytest.raises(TracingError) as exc:
        replay_study([*records, records[-1]], study_hash("s1"))
    assert exc.value.code == "steps_ambiguous"


def test_a_missing_node_step_is_a_replay_mismatch() -> None:
    records, _ = _rerun_study()
    gapped = [r for r in records if not (r.attempt == 2 and r.node_id == "assess_pleura")]

    with pytest.raises(TracingError) as exc:
        replay_study(gapped, study_hash("s1"))
    assert exc.value.code == "replay_mismatch"


def test_replay_starts_from_the_logged_state_even_if_reports_follow() -> None:
    """The study_start state is used as logged, never rebuilt (decision 0013)."""
    initial = _initial()
    initial.report_versions = [Report(text="carried", version=1)]  # odd, but logged
    records, last = _attempt(1, initial)
    records.append(_study_end(1, last, last))

    assert replay_study(records, study_hash("s1")).report_versions == initial.report_versions
