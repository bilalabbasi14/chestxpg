"""Step records from the executor: one per path step, a study_start per attempt and a
study_end per study, replaying exactly to the logged final state (spec §12.3, §4.3, §5.2;
decision 0013)."""

import itertools
from collections.abc import Callable

import pytest

from chestxpg.backends.scripted import ScriptedController, ScriptedGuidance
from chestxpg.enums import FailureCode, Outcome, RegionStatus
from chestxpg.executor import ExecutorConfig, NodeContext, NodeRunners, execute
from chestxpg.executor._attempt import initial_state
from chestxpg.executor._graph import GraphView
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import NodeType
from chestxpg.state import State
from chestxpg.tracing import (
    CallRecord,
    DecisionRecord,
    StepKind,
    StepRecord,
    StudyRecord,
    TracingError,
)
from chestxpg.vocab import Vocabulary
from tests.fakes.runners import ScriptedRunners, Visit
from tests.fakes.tracer import InMemoryTracer, StepRecordingTracer, assert_replays
from tests.unit.executor.conftest import (
    AIR_LEAK_RIGHT,
    STUDY,
    Run,
    edge_of,
    graph_data,
    make_graph,
)
from tests.unit.executor.test_budget_failures import SECTION_5_2, _fluid


def _recovered_rerun(vocab: Vocabulary) -> Run:
    runners = ScriptedRunners({"assess_heart": [Visit(raises=RuntimeError("transient")), Visit()]})
    return Run(vocab, runners=runners)


def _raised_after_calls(vocab: Vocabulary) -> Run:
    """Both attempts raise after two calls: the calls reach the final state's budget."""
    visit = Visit(raises=RuntimeError("backend down"), calls_before_raise=2)
    return Run(vocab, runners=ScriptedRunners({"assess_heart": [visit]}))


def _timeout(vocab: Vocabulary) -> Run:
    ticks = itertools.count(0, 100)
    return Run(vocab, config=ExecutorConfig(time_limit_s=10, clock=lambda: float(next(ticks))))


def _condition_error(vocab: Vocabulary) -> Run:
    data = graph_data()
    edge_of(data, "assess_lung_right", "zoom_lung_right")["condition"] = (
        "region_status('heart')=='pending'"
    )
    runners = ScriptedRunners({"quality": [Visit(drop_regions=True)]})
    return Run(vocab, make_graph(data), runners=runners)


def _triggered_zoom(vocab: Vocabulary) -> Run:
    runners = ScriptedRunners({"assess_lung_right": [Visit(evidence=[AIR_LEAK_RIGHT])]})
    return Run(vocab, runners=runners)


def _probe_chosen(vocab: Vocabulary) -> Run:
    return Run(
        vocab,
        runners=_fluid(),
        guidance=ScriptedGuidance(["Suggested action: probe_pleura"]),
        controller=ScriptedController(["probe_pleura"]),
    )


SCENARIOS: dict[str, Callable[[Vocabulary], Run]] = {
    "normal": Run,
    **{code.value: build for code, build in SECTION_5_2.items()},
    "recovered_rerun": _recovered_rerun,
    "raised_after_calls": _raised_after_calls,
    "timeout": _timeout,
    "condition_error": _condition_error,
    "triggered_zoom": _triggered_zoom,
    "probe_chosen": _probe_chosen,
}


def _of(run: Run, kind: StepKind) -> list[StepRecord]:
    return [s for s in run.tracer.steps if s.kind is kind]


def _node_step(run: Run, node_id: str, attempt: int = 1) -> StepRecord:
    (found,) = [
        s
        for s in run.tracer.steps
        if s.kind is StepKind.NODE and s.node_id == node_id and s.attempt == attempt
    ]
    return found


# ---------------------------------------------------------------------------
# exact replay in every scenario
# ---------------------------------------------------------------------------


@pytest.mark.integrity
@pytest.mark.parametrize("name", list(SCENARIOS))
def test_replay_reproduces_the_final_state(vocab: Vocabulary, name: str) -> None:
    run = SCENARIOS[name](vocab)

    assert_replays(run.tracer.steps, run.tracer.studies)


# ---------------------------------------------------------------------------
# record layout
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_one_node_record_per_path_step_between_start_and_end(vocab: Vocabulary) -> None:
    run = Run(vocab)
    steps = run.tracer.steps
    cap = run.graph.budget.max_calls
    assert isinstance(cap, int)

    assert [s.kind for s in steps] == [
        StepKind.STUDY_START,
        *[StepKind.NODE] * len(run.state.path),
        StepKind.STUDY_END,
    ]
    nodes = _of(run, StepKind.NODE)
    assert [(s.step, s.node_id, s.outcome) for s in nodes] == [
        (p.step, p.node_id, p.outcome) for p in run.state.path
    ]
    assert [s.delta.path_step for s in nodes] == run.state.path
    assert all(s.attempt == 1 for s in steps)
    assert all(s.budget_remaining == cap - s.calls_used for s in steps)
    assert nodes[-1].calls_used == run.state.budget.calls_used
    (end,) = _of(run, StepKind.STUDY_END)
    assert end.step == len(run.state.path)
    assert end.delta.evidence_added == [] and end.delta.failures_added == []


@pytest.mark.integrity
def test_logged_initial_state_is_the_executors(vocab: Vocabulary) -> None:
    run = Run(vocab)
    (start,) = _of(run, StepKind.STUDY_START)

    assert start.initial_state == initial_state(GraphView.build(run.graph, vocab), STUDY)
    assert start.initial_state is not None
    assert {r.status for r in start.initial_state.regions.values()} == {RegionStatus.PENDING}


def test_calls_carry_their_attempt(vocab: Vocabulary) -> None:
    run = _recovered_rerun(vocab)

    attempts = {c.attempt for c in run.tracer.calls}
    assert attempts == {1, 2}
    for record in run.tracer.calls:
        assert f":a{record.attempt}:" in record.call_id


def test_decisions_carry_their_attempt(vocab: Vocabulary) -> None:
    """A rerun repeats every DECIDE step; the attempt tells the two apart (decision 0011)."""
    run = _recovered_rerun(vocab)
    by_attempt = {
        attempt: [(d.step, d.decision_node) for d in run.tracer.decisions if d.attempt == attempt]
        for attempt in (1, 2)
    }

    assert {d.attempt for d in run.tracer.decisions} == {1, 2}
    assert by_attempt[1] and by_attempt[2][: len(by_attempt[1])] == by_attempt[1]
    nodes = {(s.attempt, s.step, s.node_id) for s in _of(run, StepKind.NODE)}
    assert all((d.attempt, d.step, d.decision_node) in nodes for d in run.tracer.decisions)


# ---------------------------------------------------------------------------
# where executor bookkeeping lands
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_rerun_gives_a_study_start_per_attempt_and_one_study_end(vocab: Vocabulary) -> None:
    run = _recovered_rerun(vocab)

    assert [s.attempt for s in _of(run, StepKind.STUDY_START)] == [1, 2]
    (end,) = _of(run, StepKind.STUDY_END)
    assert end.attempt == 2
    assert [(f.at, f.record.code) for f in end.delta.failures_added] == [
        (0, FailureCode.SYSTEM_FAIL)
    ]
    assert _of(run, StepKind.NODE)[0].step == 0
    assert [s.step for s in _of(run, StepKind.NODE) if s.attempt == 2] == list(
        range(len(run.state.path))
    )


@pytest.mark.integrity
def test_empty_report_after_two_failures_is_in_study_end(vocab: Vocabulary) -> None:
    run = SECTION_5_2[FailureCode.SYSTEM_FAIL](vocab)
    (end,) = _of(run, StepKind.STUDY_END)

    assert end.attempt == 2
    assert end.delta.report is not None and end.delta.report.after is not None
    assert end.delta.report.after.text == ""
    assert [f.record.code for f in end.delta.failures_added] == [FailureCode.SYSTEM_FAIL] * 2


@pytest.mark.integrity
def test_not_assessed_after_a_failed_read_is_in_that_nodes_step(vocab: Vocabulary) -> None:
    run = SECTION_5_2[FailureCode.PARSE_FAIL](vocab)
    step = _node_step(run, "assess_pleura")

    (change,) = [c for c in step.delta.regions_changed if c.region == "pleura"]
    assert change.after.status is RegionStatus.NOT_ASSESSED
    assert [f.record.code for f in step.delta.failures_added] == [FailureCode.PARSE_FAIL]


def test_study_normal_is_in_the_end_nodes_step(vocab: Vocabulary) -> None:
    run = Run(vocab)
    end = _node_step(run, "end")

    assert end.delta.derived is not None
    assert end.delta.derived.after == run.state.derived


def test_forced_template_is_in_the_budget_step(vocab: Vocabulary) -> None:
    run = SECTION_5_2[FailureCode.FORCED_TEMPLATE](vocab)
    last = _of(run, StepKind.NODE)[-1]

    assert last.delta.report is not None and last.delta.report.after == run.state.report
    assert [f.record.code for f in last.delta.failures_added] == [FailureCode.FORCED_TEMPLATE]


def test_reserve_for_a_node_is_in_its_own_step(vocab: Vocabulary) -> None:
    """`calls_reserved` is set before the runner, so it belongs to the node it is for."""
    run = Run(vocab)
    for visited, seen in zip(run.runners.visits, run.runners.seen_states, strict=True):
        step = _node_step(run, visited)
        assert step.delta.budget.calls_reserved == seen.budget.calls_reserved


# ---------------------------------------------------------------------------
# tracers without step records still work
# ---------------------------------------------------------------------------


class _ThreeMethodTracer:
    def __init__(self) -> None:
        self.studies: list[StudyRecord] = []

    def log_call(self, record: CallRecord) -> None:
        pass

    def log_study(self, record: StudyRecord) -> None:
        self.studies.append(record)

    def log_decision(self, record: DecisionRecord) -> None:
        pass


@pytest.mark.parametrize("tracer_type", [InMemoryTracer, _ThreeMethodTracer])
def test_tracers_without_log_step_get_the_same_study(
    vocab: Vocabulary, tracer_type: type[InMemoryTracer] | type[_ThreeMethodTracer]
) -> None:
    recorded = _probe_chosen(vocab)
    tracer = tracer_type()
    state = execute(
        recorded.graph,
        STUDY,
        vocabulary=vocab,
        backends=make_backends(
            ScriptedGuidance(["Suggested action: probe_pleura"]),
            ScriptedController(["probe_pleura"]),
        ),
        tracer=tracer,
        runners=_fluid().registry(),
    )

    assert state == recorded.state
    assert tracer.studies[0].final_state == recorded.tracer.studies[0].final_state
    assert recorded.tracer.steps  # and the recording tracer did get step records


# ---------------------------------------------------------------------------
# tracing errors abort the run; they are never study failures
# ---------------------------------------------------------------------------


class _ChangesTheImage:
    """A faulty runner: changes an identity field, which no delta can express."""

    runs = 0

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        type(self).runs += 1
        new = state.model_copy(deep=True)
        new.image_ref = "another-image"
        return new, Outcome.OK


def _execute(vocab: Vocabulary, tracer: InMemoryTracer, runners: NodeRunners) -> State:
    return execute(
        make_graph(),
        STUDY,
        vocabulary=vocab,
        backends=make_backends(ScriptedGuidance(), ScriptedController()),
        tracer=tracer,
        runners=runners,
    )


@pytest.mark.integrity
def test_an_unrepresentable_change_aborts_the_run(vocab: Vocabulary) -> None:
    registry = ScriptedRunners().registry()
    factories = {**registry.factories, NodeType.QUALITY_CHECK: _ChangesTheImage}
    runners = NodeRunners(factories=factories, forced_template=registry.forced_template)
    tracer = StepRecordingTracer()
    _ChangesTheImage.runs = 0

    with pytest.raises(TracingError) as exc:
        _execute(vocab, tracer, runners)
    assert exc.value.code == "delta_unrepresentable"
    assert f"study {STUDY.study_id}" in exc.value.message
    assert "attempt 1, step 1, node quality" in exc.value.message
    assert _ChangesTheImage.runs == 1  # no rerun
    assert tracer.studies == []  # no study record, so no system_fail for it


class _RefusingTracer(StepRecordingTracer):
    def log_call(self, record: CallRecord) -> None:
        raise TracingError("writer_closed", "the tracer is closed")


@pytest.mark.integrity
def test_a_tracer_refusal_aborts_the_run(vocab: Vocabulary) -> None:
    scripted = ScriptedRunners()
    tracer = _RefusingTracer()

    with pytest.raises(TracingError) as exc:
        _execute(vocab, tracer, scripted.registry())
    assert exc.value.code == "writer_closed"
    assert scripted.visits == ["quality"]  # the first call's log stopped the run, no rerun
    assert tracer.studies == []
