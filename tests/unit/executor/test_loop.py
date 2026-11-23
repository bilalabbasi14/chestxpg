"""Transition loop: state init, NEXT / TRIGGERS, revisit caps, refusal, purity, tracing
(spec §4.2-4.3, §12.3; decisions 0006, 0007, 0009)."""

import pytest

from chestxpg.backends.scripted import ScriptedController
from chestxpg.enums import Arm, Assertion, Outcome, RegionStatus, Side, Split
from chestxpg.executor import ExecutorConfig, GraphNotRunnableError, StudyInput, execute
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import NodeType, graph_sha256
from chestxpg.vocab import Vocabulary
from tests.fakes.runners import RUNNER_TYPES, ScriptedRunners, Visit
from tests.fakes.tracer import InMemoryTracer
from tests.unit.executor.conftest import (
    AIR_LEAK_RIGHT,
    BACKBONE_PATH,
    STUDY,
    Run,
    edge_of,
    entry,
    graph_data,
    make_graph,
)

# ---------------------------------------------------------------------------
# START -> END
# ---------------------------------------------------------------------------


def test_backbone_runs_start_to_end_and_path_matches_the_graph(vocab: Vocabulary) -> None:
    run = Run(vocab)

    assert run.path == BACKBONE_PATH
    edges = {(e.source, e.target) for e in run.graph.edges}
    for a, b in zip(run.path, run.path[1:], strict=False):
        assert (a, b) in edges
    assert [s.step for s in run.state.path] == list(range(len(BACKBONE_PATH)))
    assert all(s.outcome is Outcome.OK for s in run.state.path)
    assert run.state.report is not None and run.state.report.text == "fake report"
    assert run.state.failures == []


def test_state_initialised_from_study_and_graph(vocab: Vocabulary) -> None:
    run = Run(vocab)
    first = run.runners.seen_states[0]  # state handed to the first runner (quality)

    assert list(first.regions) == ["lung_right", "lung_left", "pleura", "heart"]  # coverage list
    assert {r.status for r in first.regions.values()} == {RegionStatus.PENDING}
    assert (first.study_id, first.split, first.arm, first.run) == (
        "study-1",
        Split.DEV,
        Arm.D,
        None,
    )
    assert first.graph_id == run.graph.graph_id
    assert first.image_ref == "img-1"


def test_arm_f_run_number_carried_into_state(vocab: Vocabulary) -> None:
    study = StudyInput(study_id="s", split=Split.DEV, arm=Arm.F, run=2, image_ref="i")
    runners = ScriptedRunners()
    state = execute(
        make_graph(),
        study,
        vocabulary=vocab,
        backends=make_backends(),
        tracer=InMemoryTracer(),
        runners=runners.registry(),
    )

    assert (state.arm, state.run) == (Arm.F, 2)


@pytest.mark.integrity
def test_all_regions_initialised_before_the_first_condition(vocab: Vocabulary) -> None:
    """Decision 0006: region_status() of a region missing from state is an error."""
    data = graph_data()
    edge_of(data, "assess_lung_right", "zoom_lung_right")["condition"] = (
        "region_status('heart')=='pending'"
    )
    run = Run(vocab, make_graph(data))

    assert "zoom_lung_right" in run.path  # evaluated true on the first condition
    assert run.state.failures == []


# ---------------------------------------------------------------------------
# TRIGGERS
# ---------------------------------------------------------------------------


def test_trigger_fires_when_its_condition_holds(vocab: Vocabulary) -> None:
    runners = ScriptedRunners({"assess_lung_right": [Visit(evidence=[AIR_LEAK_RIGHT])]})
    run = Run(vocab, runners=runners)

    assert run.path[2:5] == ["assess_lung_right", "zoom_lung_right", "decide_lung_right"]


def test_trigger_does_not_fire_when_its_condition_is_false(vocab: Vocabulary) -> None:
    assert "zoom_lung_right" not in Run(vocab).path


def _two_triggers(second_condition: str = "count(e.concept=='AIR_LEAK') >= 0") -> dict:
    """The backbone with a second triggered ZOOM after the right lung."""
    data = graph_data()
    data["nodes"].append(
        {"id": "zoom_two", "type": "ZOOM", "crop": "crop:right", "concept": "AIR_LEAK"}
    )
    data["edges"] += [
        {
            "source": "assess_lung_right",
            "target": "zoom_two",
            "relation": "TRIGGERS",
            "condition": second_condition,
        },
        {"source": "zoom_two", "target": "decide_lung_right", "relation": "NEXT"},
    ]
    return data


@pytest.mark.integrity
def test_every_true_trigger_fires_in_edge_order(vocab: Vocabulary) -> None:
    """§4.3: TRIGGERS edges fire deterministically when their condition holds (all of them),
    as side trips; the walk then continues at the ASSESS_REGION node's NEXT target."""
    runners = ScriptedRunners({"assess_lung_right": [Visit(evidence=[AIR_LEAK_RIGHT])]})
    run = Run(vocab, make_graph(_two_triggers()), runners=runners)

    assert run.path[2:6] == [
        "assess_lung_right",
        "zoom_lung_right",
        "zoom_two",
        "decide_lung_right",
    ]


def test_trigger_conditions_are_read_once_after_the_region_read(vocab: Vocabulary) -> None:
    """The second trigger needs evidence only the first ZOOM adds: it does not fire."""
    second = "any(e.concept=='AIR_LEAK' and e.assertion=='present_definite')"
    confirmed = entry("zoomed", "AIR_LEAK", Assertion.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    runners = ScriptedRunners(
        {
            "assess_lung_right": [Visit(evidence=[AIR_LEAK_RIGHT])],
            "zoom_lung_right": [Visit(evidence=[confirmed])],
        }
    )
    run = Run(vocab, make_graph(_two_triggers(second)), runners=runners)

    assert "zoom_lung_right" in run.path
    assert "zoom_two" not in run.path


@pytest.mark.integrity
def test_later_trigger_refused_at_the_reserve_is_logged(vocab: Vocabulary) -> None:
    """cap 9: after assess_lung_right 2 calls are used and the reserve from
    decide_lung_right is 6 (spec v0.7.3 §2.3; no call at VERIFY_EVIDENCE or FINAL_CHECK).
    The first ZOOM fits (9 - 2 - 6 = 1); after it, 9 - 3 - 6 = 0 is too little for the
    second."""
    data = _two_triggers()
    data["budget"]["max_calls"] = 9
    runners = ScriptedRunners({"assess_lung_right": [Visit(evidence=[AIR_LEAK_RIGHT])]})
    run = Run(vocab, make_graph(data), runners=runners)

    assert "zoom_lung_right" in run.path
    assert "zoom_two" not in run.path
    (floor,) = [f for f in run.state.failures if f.code.value == "budget_floor"]
    assert floor.node_id == "assess_lung_right"
    assert "zoom_two" in floor.detail


def test_later_trigger_refused_at_the_reserve_names_its_target(vocab: Vocabulary) -> None:
    data = _two_triggers()
    data["budget"]["max_calls"] = 9
    runners = ScriptedRunners({"assess_lung_right": [Visit(evidence=[AIR_LEAK_RIGHT])]})
    run = Run(vocab, make_graph(data), runners=runners)
    (floor,) = [f for f in run.state.failures if f.code.value == "budget_floor"]

    assert floor.targets == ["zoom_two"]  # the refused trigger only, not the one that fired


# ---------------------------------------------------------------------------
# revisit cap
# ---------------------------------------------------------------------------


def _probe_loop(vocab: Vocabulary, max_revisits: int) -> Run:
    from tests.unit.executor.conftest import PLEURAL_FLUID

    data = graph_data()
    data["cycle_policy"]["max_revisits_per_node"] = max_revisits
    runners = ScriptedRunners({"assess_pleura": [Visit(evidence=[PLEURAL_FLUID])]})
    return Run(
        vocab, make_graph(data), runners=runners, controller=ScriptedController(["probe_pleura"])
    )


def test_revisit_cap_bounds_the_probe_loop(vocab: Vocabulary) -> None:
    run = _probe_loop(vocab, max_revisits=1)

    assert run.path.count("probe_pleura") == 1
    assert run.path.count("decide_pleura") == 2  # 1 visit + 1 revisit
    assert run.path[-1] == "end"


def test_no_revisits_means_the_loop_is_never_entered(vocab: Vocabulary) -> None:
    run = _probe_loop(vocab, max_revisits=0)

    assert "probe_pleura" not in run.path
    assert run.path.count("decide_pleura") == 1


def test_option_refused_at_the_revisit_cap_is_not_logged(vocab: Vocabulary) -> None:
    """§4.3: an option refused at the revisit cap is skipped without a log record (only a
    refusal at the reserve is a `budget_floor`)."""
    run = _probe_loop(vocab, max_revisits=1)
    decisions = [d for d in run.tracer.decisions if d.decision_node == "decide_pleura"]

    # second visit: probe_pleura's condition still holds, but decide_pleura could not be
    # re-entered after it, so the option is dropped without any record
    assert [d.admissible for d in decisions] == [["probe_pleura", "proceed"], ["proceed"]]
    assert run.state.failures == []


# ---------------------------------------------------------------------------
# refusal, purity
# ---------------------------------------------------------------------------


@pytest.mark.integrity
@pytest.mark.parametrize("field", ["max_calls", "reserved_for_guaranteed"])
def test_placeholder_budget_is_refused_before_any_call(vocab: Vocabulary, field: str) -> None:
    data = graph_data()
    data["budget"][field] = "<set from P0>"
    runners = ScriptedRunners()
    tracer = InMemoryTracer()

    with pytest.raises(GraphNotRunnableError, match="placeholder"):
        execute(
            make_graph(data),
            STUDY,
            vocabulary=vocab,
            backends=make_backends(),
            tracer=tracer,
            runners=runners.registry(),
        )
    assert runners.visits == []
    assert (tracer.calls, tracer.decisions, tracer.studies) == ([], [], [])


def test_missing_runner_for_a_node_type_is_refused(vocab: Vocabulary) -> None:
    runners = ScriptedRunners()
    registry = runners.registry([t for t in RUNNER_TYPES if t is not NodeType.PROBE])

    with pytest.raises(GraphNotRunnableError, match="PROBE"):
        execute(
            make_graph(),
            STUDY,
            vocabulary=vocab,
            backends=make_backends(),
            tracer=InMemoryTracer(),
            runners=registry,
        )


def test_execute_defaults_to_the_standard_runners(vocab: Vocabulary) -> None:
    """Decision 0010: without `runners`, execute() uses standard_runners(); here they call
    the Phase 0 stub VLM, which raises, so both attempts end in system_fail."""
    state = execute(
        make_graph(), STUDY, vocabulary=vocab, backends=make_backends(), tracer=InMemoryTracer()
    )

    assert [f.code.value for f in state.failures] == ["system_fail", "system_fail"]
    assert "NotImplementedError" in state.failures[-1].detail


@pytest.mark.integrity
def test_graph_and_vocabulary_are_never_mutated(vocab: Vocabulary) -> None:
    graph = make_graph()
    before_graph = graph.model_dump(mode="json")
    before_vocab = (
        vocab.sha256,
        [vocab.concept(c) for c in vocab.concept_ids()],
        [vocab.question_set(r) for r in vocab.region_ids()],
    )
    runners = ScriptedRunners({"assess_lung_right": [Visit(evidence=[AIR_LEAK_RIGHT])]})

    Run(vocab, graph, runners=runners)

    assert graph.model_dump(mode="json") == before_graph
    assert (
        vocab.sha256,
        [vocab.concept(c) for c in vocab.concept_ids()],
        [vocab.question_set(r) for r in vocab.region_ids()],
    ) == before_vocab


# ---------------------------------------------------------------------------
# tracing (§12.3)
# ---------------------------------------------------------------------------


def test_every_call_is_traced_and_counted(vocab: Vocabulary) -> None:
    run = Run(vocab, config=ExecutorConfig(run_id="run-7"))
    steps = {s.node_id: s.step for s in run.state.path}

    # quality, four reads, verify, the final check's review: no call for the report
    assert len(run.tracer.calls) == run.state.budget.calls_used == 7
    for record in run.tracer.calls:
        assert record.run_id == "run-7"
        assert record.graph_hash == graph_sha256(run.graph)
        assert record.vocabulary_hash == vocab.sha256
        assert record.study_hash == "study-1"
        assert record.step == steps[record.node_id]
    assert len({r.call_id for r in run.tracer.calls}) == 7
    assert run.state.budget.tokens_in == 7 * 10
    assert run.state.budget.tokens_out == 7 * 5


def test_one_study_record_with_totals(vocab: Vocabulary) -> None:
    run = Run(vocab)
    (study,) = run.tracer.studies

    assert study.final_state == run.state
    assert study.path == run.state.path
    assert study.totals.calls == 7
    assert study.report_versions == [run.state.report]


class RecordingClock:
    """A clock that advances 1.5 s per reading and keeps every reading."""

    def __init__(self) -> None:
        self.readings: list[float] = []

    def __call__(self) -> float:
        self.readings.append(1.5 * len(self.readings))
        return self.readings[-1]


@pytest.mark.integrity
def test_study_totals_log_wall_clock_time_over_every_attempt(vocab: Vocabulary) -> None:
    """§6 step 7 (B2.15): wall-clock per study, separately from the summed call latency;
    from the study's start to its end, both attempts included."""
    clock = RecordingClock()
    runners = ScriptedRunners({"assess_heart": [Visit(raises=RuntimeError("transient")), Visit()]})
    run = Run(vocab, runners=runners, config=ExecutorConfig(clock=clock))
    (study,) = run.tracer.studies

    assert study.totals.wall_clock_s == clock.readings[-1] - clock.readings[0]
    assert study.totals.wall_clock_s > 0
    assert study.totals.latency_s == sum(c.latency_s for c in run.tracer.calls)


def test_path_step_carries_the_nodes_last_call_id(vocab: Vocabulary) -> None:
    run = Run(vocab)
    by_node = {r.node_id: r.call_id for r in run.tracer.calls}

    for step in run.state.path:
        assert step.call_id == by_node.get(step.node_id)
