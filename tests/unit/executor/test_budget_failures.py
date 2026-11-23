"""Budget reserve, exhaustion and §5.2 failure handling (spec §3.1, §5.2, §9.3;
decisions 0006, 0007, 0009). Every §5.2 row is reached by a scripted fault."""

import itertools
from collections.abc import Callable

import pytest

from chestxpg.backends.scripted import ScriptedController, ScriptedGuidance
from chestxpg.conditions import ConditionError
from chestxpg.enums import FailureCode, Outcome, RegionStatus
from chestxpg.executor import ExecutorConfig
from chestxpg.state import FinalCheckResult
from chestxpg.vocab import Vocabulary
from tests.fakes.runners import ScriptedRunners, Visit
from tests.unit.executor.conftest import (
    AIR_LEAK_RIGHT,
    PLEURAL_FLUID,
    Run,
    edge_of,
    graph_data,
    make_graph,
)


def _capped(cap: int) -> dict:
    data = graph_data()
    data["budget"]["max_calls"] = cap
    return data


def _fluid(**visit: object) -> ScriptedRunners:
    return ScriptedRunners({"assess_pleura": [Visit(evidence=[PLEURAL_FLUID], **visit)]})


# ---------------------------------------------------------------------------
# reserve for invariant-guaranteed steps (Q1)
# ---------------------------------------------------------------------------


def test_decide_costs_two_only_with_an_option_edge(vocab: Vocabulary) -> None:
    """0009 amendment: the executor's cost table is the validator's (B5)."""
    from chestxpg.executor._graph import GraphView

    view = GraphView.build(make_graph(), vocab)

    assert view.cost["decide_pleura"] == 2  # has an OPTION edge to the PROBE
    assert view.cost["decide_lung_right"] == view.cost["decide_heart"] == 0


@pytest.mark.integrity
def test_reserve_is_worst_case_of_guaranteed_nodes_still_ahead(vocab: Vocabulary) -> None:
    """ASSESS_REGION max_calls 2 each, VERIFY 0, GENERATE 0, FINAL_CHECK F1 0 (0009 table;
    spec v0.7.3 §2.3; researcher decisions 2026-11-19 and 2026-11-23)."""
    run = Run(vocab)
    reserve = {
        node_id: state.budget.calls_reserved
        for node_id, state in zip(run.runners.visits, run.runners.seen_states, strict=True)
    }

    assert reserve == {
        "quality": 4 * 2 + 0 + 0 + 0,
        "assess_lung_right": 4 * 2 + 0 + 0 + 0,
        "assess_lung_left": 3 * 2 + 0 + 0 + 0,
        "assess_pleura": 2 * 2 + 0 + 0 + 0,
        "assess_heart": 2 + 0 + 0 + 0,
        "verify": 0 + 0 + 0,
        "generate": 0 + 0,
        "final": 0,
    }


@pytest.mark.integrity
@pytest.mark.parametrize(("cap", "admitted"), [(11, True), (10, False)])
def test_advised_option_refused_at_the_reserve(vocab: Vocabulary, cap: int, admitted: bool) -> None:
    """At decide_pleura 4 calls are used; reserve ahead = 2; PROBE k=3 + DECIDE 2 = 5.
    cap 11: 7 - 2 = 5 fits; cap 10: 6 - 2 = 4 does not."""
    run = Run(
        vocab,
        make_graph(_capped(cap)),
        runners=_fluid(),
        guidance=ScriptedGuidance(["Suggested action: probe_pleura"]),
        controller=ScriptedController(["probe_pleura"]),
    )

    assert ("probe_pleura" in run.path) is admitted
    assert ("budget_floor" in run.failure_codes) is not admitted
    if not admitted:
        assert run.guidance.contexts == [] and run.controller.calls == []
        record = next(d for d in run.tracer.decisions if d.decision_node == "decide_pleura")
        assert record.admissible == ["proceed"]


@pytest.mark.integrity
@pytest.mark.parametrize(("cap", "fired"), [(9, True), (8, False)])
def test_triggered_check_refused_at_the_reserve(vocab: Vocabulary, cap: int, fired: bool) -> None:
    """After assess_lung_right 2 calls are used; reserve from decide_lung_right on = 6;
    ZOOM costs 1. cap 9 fits, cap 8 does not."""
    runners = ScriptedRunners({"assess_lung_right": [Visit(evidence=[AIR_LEAK_RIGHT])]})
    run = Run(vocab, make_graph(_capped(cap)), runners=runners)

    assert ("zoom_lung_right" in run.path) is fired
    assert ("budget_floor" in run.failure_codes) is not fired


@pytest.mark.integrity
def test_budget_floor_names_the_refused_option(vocab: Vocabulary) -> None:
    run = Run(vocab, make_graph(_capped(10)), runners=_fluid())
    (floor,) = [f for f in run.state.failures if f.code is FailureCode.BUDGET_FLOOR]

    assert (floor.node_id, floor.targets) == ("decide_pleura", ["probe_pleura"])


@pytest.mark.integrity
def test_budget_floor_names_the_refused_trigger_target(vocab: Vocabulary) -> None:
    runners = ScriptedRunners({"assess_lung_right": [Visit(evidence=[AIR_LEAK_RIGHT])]})
    run = Run(vocab, make_graph(_capped(8)), runners=runners)
    (floor,) = [f for f in run.state.failures if f.code is FailureCode.BUDGET_FLOOR]

    assert (floor.node_id, floor.targets) == ("assess_lung_right", ["zoom_lung_right"])


def test_controller_sees_the_non_reserved_budget_after_the_decide_calls(
    vocab: Vocabulary,
) -> None:
    """CC-6: calls remaining (40 - 4 used) - reserve of the continuation (2) - this DECIDE
    node's own guidance and controller calls (2)."""
    run = Run(vocab, runners=_fluid(), guidance=ScriptedGuidance(["Suggested action: none"]))
    (context, _) = run.controller.calls[0]

    assert context.calls_remaining == (40 - 4) - 2 - 2


def test_failed_guidance_call_still_counts_in_the_controller_budget(vocab: Vocabulary) -> None:
    run = Run(vocab, runners=_fluid(), guidance=ScriptedGuidance([RuntimeError("down")]))
    (context, _) = run.controller.calls[0]

    assert context.calls_remaining == (40 - 4) - 2 - 2


@pytest.mark.integrity
def test_budget_exhausted_before_report_uses_the_forced_template(vocab: Vocabulary) -> None:
    """cap 5: quality and three assessments use 4; assess_heart (2 calls at worst) cannot
    run, so the report is not reached. GENERATE_REPORT itself costs nothing since spec
    v0.7.3 W-1, so the budget can only run out before the report at an earlier node."""
    run = Run(vocab, make_graph(_capped(5)))

    assert run.runners.forced_template.calls == 1
    assert run.state.report is not None
    assert run.state.report.text == "forced template report"
    assert run.path[-1] == "assess_heart"
    assert run.state.path[-1].outcome is Outcome.BUDGET_EXHAUSTED
    assert run.failure_codes == ["forced_template"]
    assert [f.cause for f in run.state.failures] == ["budget"]
    assert "assess_heart" not in run.runners.visits and "generate" not in run.runners.visits
    assert run.state.budget.calls_used == 4


@pytest.mark.integrity
def test_forced_template_failing_its_check_is_kept_and_logged(vocab: Vocabulary) -> None:
    """CC-1 (B2.21): the template's measured check results stay on the report; each
    failing check is named in one `final_check_failed` record (spec v0.7.3 §2.2, which
    renames `template_check_failed`)."""
    runners = ScriptedRunners()
    runners.forced_template.final_check = FinalCheckResult(
        coverage=False, traceability=True, contradiction=False, laterality=True
    )
    run = Run(vocab, make_graph(_capped(5)), runners=runners)

    assert run.state.report is not None
    assert run.state.report.text == "forced template report"
    assert run.state.report.final_check == runners.forced_template.final_check
    assert [(f.code.value, f.detail, f.cause) for f in run.state.failures] == [
        ("forced_template", "budget exhausted before the report", "budget"),
        ("final_check_failed", "coverage, contradiction", None),
    ]
    assert {f.step for f in run.state.failures} == {len(run.state.path) - 1}


def test_forced_template_passing_its_check_logs_nothing_more(vocab: Vocabulary) -> None:
    runners = ScriptedRunners()
    runners.forced_template.final_check = FinalCheckResult(
        coverage=True, traceability=True, contradiction=True, laterality=True
    )
    run = Run(vocab, make_graph(_capped(5)), runners=runners)

    assert run.failure_codes == ["forced_template"]


def test_runner_reporting_budget_exhausted_uses_the_forced_template(vocab: Vocabulary) -> None:
    runners = ScriptedRunners({"assess_heart": [Visit(outcome=Outcome.BUDGET_EXHAUSTED)]})
    run = Run(vocab, runners=runners)

    assert run.runners.forced_template.calls == 1
    assert run.failure_codes == ["forced_template"]
    assert [f.cause for f in run.state.failures] == ["budget"]


def test_once_the_report_is_written_the_final_check_always_runs(vocab: Vocabulary) -> None:
    """cap 6: the report is written (GENERATE_REPORT costs nothing) and the final check runs
    on no budget at all: it makes no model call (researcher decision 2026-11-19)."""
    run = Run(vocab, make_graph(_capped(6)))

    assert run.runners.forced_template.calls == 0
    assert run.state.report is not None and run.state.report.text == "fake report"
    assert run.path[-2:] == ["final", "end"]
    assert all(step.outcome is not Outcome.BUDGET_EXHAUSTED for step in run.state.path)


# ---------------------------------------------------------------------------
# §5.2: every row has a code path and a FailureCode
# ---------------------------------------------------------------------------


def _parse_fail(vocab: Vocabulary) -> Run:
    """Unparsable after the node's one retry: 2 calls, outcome parse_fail."""
    runners = ScriptedRunners({"assess_pleura": [Visit(calls=2, outcome=Outcome.PARSE_FAIL)]})
    return Run(vocab, runners=runners)


def _concept_unmapped(vocab: Vocabulary) -> Run:
    runners = ScriptedRunners({"assess_heart": [Visit(failures=[FailureCode.CONCEPT_UNMAPPED])]})
    return Run(vocab, runners=runners)


def _refused(vocab: Vocabulary) -> Run:
    runners = ScriptedRunners({"assess_pleura": [Visit(outcome=Outcome.REFUSED)]})
    return Run(vocab, runners=runners)


def _invalid_choice(vocab: Vocabulary) -> Run:
    return Run(vocab, runners=_fluid(), controller=ScriptedController(["assess_nowhere"]))


def _guidance_fail(vocab: Vocabulary) -> Run:
    return Run(vocab, runners=_fluid(), guidance=ScriptedGuidance([RuntimeError("down")]))


def _advice_discarded(vocab: Vocabulary) -> Run:
    advice = "There is free air on the right.\nSuggested action: probe_pleura"
    return Run(vocab, runners=_fluid(), guidance=ScriptedGuidance([advice]))


def _budget_floor(vocab: Vocabulary) -> Run:
    return Run(vocab, make_graph(_capped(10)), runners=_fluid())


def _forced_template(vocab: Vocabulary) -> Run:
    return Run(vocab, make_graph(_capped(5)))


def _system_fail(vocab: Vocabulary) -> Run:
    runners = ScriptedRunners({"assess_heart": [Visit(raises=RuntimeError("node crashed"))]})
    return Run(vocab, runners=runners)


SECTION_5_2: dict[FailureCode, Callable[[Vocabulary], Run]] = {
    FailureCode.PARSE_FAIL: _parse_fail,
    FailureCode.CONCEPT_UNMAPPED: _concept_unmapped,
    FailureCode.REFUSED: _refused,
    FailureCode.INVALID_CHOICE: _invalid_choice,
    FailureCode.GUIDANCE_FAIL: _guidance_fail,
    FailureCode.ADVICE_DISCARDED: _advice_discarded,
    FailureCode.BUDGET_FLOOR: _budget_floor,
    FailureCode.FORCED_TEMPLATE: _forced_template,
    FailureCode.SYSTEM_FAIL: _system_fail,
}


# §5.5 FINAL_CHECK codes (decision 0010); covered by the final-check runner tests
FINAL_CHECK_CODES = {
    FailureCode.UNSUPPORTED_NEGATIVE,
    FailureCode.CONTRADICTION_UNRESOLVED,
    FailureCode.FINAL_CHECK_FAILED,  # also at budget exhaustion, tested above (CC-1)
}
# QUALITY_CHECK's ignored flags (decision 0010 amendment 2026-11-20); covered by the quality
# runner tests in tests/unit/executor/runners/test_assess.py
QUALITY_CODES = {FailureCode.QUALITY_FLAG_WITHOUT_REASON, FailureCode.QUALITY_FLAG_NOT_APPLIED}
# a finding kept with its attributes set to n/a (decision 0010 amendment 2026-11-20); covered
# by the region runner tests in tests/unit/executor/runners/test_assess.py
ITEM_CODES = {FailureCode.ATTRIBUTE_COERCED}


@pytest.mark.integrity
def test_every_failure_code_has_a_scenario() -> None:
    assert set(SECTION_5_2) == set(FailureCode) - FINAL_CHECK_CODES - QUALITY_CODES - ITEM_CODES


@pytest.mark.integrity
@pytest.mark.parametrize("code", list(SECTION_5_2), ids=lambda c: c.value)
def test_section_5_2_row_is_logged_with_its_failure_code(
    vocab: Vocabulary, code: FailureCode
) -> None:
    run = SECTION_5_2[code](vocab)

    assert {f.code for f in run.state.failures} == {code}
    assert run.state.report is not None
    assert len(run.tracer.studies) == 1


@pytest.mark.integrity
@pytest.mark.parametrize("scenario", [_parse_fail, _refused], ids=["parse_fail", "refused"])
def test_failed_region_read_marks_the_region_not_assessed(
    vocab: Vocabulary, scenario: Callable[[Vocabulary], Run]
) -> None:
    run = scenario(vocab)
    pleura = run.state.regions["pleura"]

    assert pleura.status is RegionStatus.NOT_ASSESSED
    assert pleura.not_assessed_concepts == vocab.question_set("pleura").finding_concepts
    assert run.path[-1] == "end"  # the run continues (runtime counterpart of I1, §3.4)


def test_parse_retry_counts_as_a_call(vocab: Vocabulary) -> None:
    run = _parse_fail(vocab)

    assert len([r for r in run.tracer.calls if r.node_id == "assess_pleura"]) == 2
    assert run.state.budget.calls_used == 8  # GENERATE_REPORT makes none (spec v0.7.3)


def test_failure_record_names_step_and_node(vocab: Vocabulary) -> None:
    run = _concept_unmapped(vocab)
    (failure,) = run.state.failures
    step = next(s.step for s in run.state.path if s.node_id == "assess_heart")

    assert (failure.node_id, failure.step) == ("assess_heart", step)


# ---------------------------------------------------------------------------
# system failures: ConditionError, executor errors, timeout; one rerun
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_condition_error_is_a_system_failure_never_false(vocab: Vocabulary) -> None:
    """Decision 0006: a ConditionError from evaluate is never read as `false`."""
    data = graph_data()
    edge_of(data, "assess_lung_right", "zoom_lung_right")["condition"] = (
        "region_status('heart')=='pending'"
    )
    runners = ScriptedRunners({"quality": [Visit(drop_regions=True)]})
    run = Run(vocab, make_graph(data), runners=runners)

    assert run.failure_codes == ["system_fail", "system_fail"]
    assert "region_not_in_state" in run.state.failures[-1].detail
    assert run.state.report is not None and run.state.report.text == ""
    assert "zoom_lung_right" not in run.runners.visits


def test_condition_error_type_is_what_evaluate_raises() -> None:
    assert issubclass(ConditionError, ValueError)


@pytest.mark.integrity
def test_executor_error_reruns_once_then_empty_report(vocab: Vocabulary) -> None:
    run = _system_fail(vocab)

    assert run.runners.visit_count("assess_heart") == 2  # first run + one rerun
    assert run.failure_codes == ["system_fail", "system_fail"]
    assert run.state.report is not None and run.state.report.text == ""
    assert run.state.report.sentences == []
    (study,) = run.tracer.studies
    assert study.final_state == run.state
    assert study.totals.calls == len(run.tracer.calls)  # both attempts are realised calls


@pytest.mark.integrity
def test_rerun_that_succeeds_keeps_its_report(vocab: Vocabulary) -> None:
    runners = ScriptedRunners({"assess_heart": [Visit(raises=RuntimeError("transient")), Visit()]})
    run = Run(vocab, runners=runners)

    assert run.state.report is not None and run.state.report.text == "fake report"
    assert run.failure_codes == ["system_fail"]
    assert "rerun" in run.state.failures[0].detail
    assert run.path == [s.node_id for s in run.state.path]
    assert run.path[-1] == "end"


def _raises_after_calls(vocab: Vocabulary, *visits: Visit) -> Run:
    return Run(vocab, runners=ScriptedRunners({"assess_heart": list(visits)}))


RAISES_AFTER_2_CALLS = Visit(raises=RuntimeError("backend down"), calls_before_raise=2)


@pytest.mark.integrity
def test_calls_a_runner_made_before_raising_are_traced_and_counted(vocab: Vocabulary) -> None:
    """§4.2: calls a runner made before raising are logged and counted (B2.4)."""
    run = _raises_after_calls(vocab, RAISES_AFTER_2_CALLS)
    heart = [c for c in run.tracer.calls if c.node_id == "assess_heart"]

    assert run.failure_codes == ["system_fail", "system_fail"]
    assert [c.attempt for c in heart] == [1, 1, 2, 2]  # both attempts' calls
    (study,) = run.tracer.studies
    assert study.totals.calls == len(run.tracer.calls)
    # the failed attempt's state (kept after two failures) counts the node's calls
    attempt_2 = [c for c in run.tracer.calls if c.attempt == 2]
    assert run.state.budget.calls_used == len(attempt_2)


@pytest.mark.integrity
def test_calls_before_a_raise_carry_the_step_the_node_would_have_taken(
    vocab: Vocabulary,
) -> None:
    run = _raises_after_calls(vocab, RAISES_AFTER_2_CALLS, Visit())
    (heart_step,) = [s.step for s in run.state.path if s.node_id == "assess_heart"]
    raised = [c for c in run.tracer.calls if c.node_id == "assess_heart" and c.attempt == 1]

    assert [c.step for c in raised] == [heart_step, heart_step]  # same walk, same step
    assert len({c.call_id for c in run.tracer.calls}) == len(run.tracer.calls)
    (study,) = run.tracer.studies
    assert study.totals.calls == len(run.tracer.calls)  # realised calls, §9.3
    # a recovered study keeps the rerun's budget only: the rerun starts fresh (V7-10)
    assert run.state.budget.calls_used == len([c for c in run.tracer.calls if c.attempt == 2])
    assert run.failure_codes == ["system_fail"]


@pytest.mark.integrity
def test_a_raising_runner_adds_no_path_step(vocab: Vocabulary) -> None:
    """Decision 0013: a node that raised did not complete its step."""
    run = _raises_after_calls(vocab, RAISES_AFTER_2_CALLS)

    assert "assess_heart" not in [s.node_id for s in run.state.path]


def test_runner_outcome_error_is_an_executor_error(vocab: Vocabulary) -> None:
    runners = ScriptedRunners({"verify": [Visit(outcome=Outcome.ERROR)]})
    run = Run(vocab, runners=runners)

    assert run.failure_codes == ["system_fail", "system_fail"]


@pytest.mark.integrity
def test_timeout_is_a_system_failure(vocab: Vocabulary) -> None:
    ticks = itertools.count(0, 100)
    config = ExecutorConfig(time_limit_s=10, clock=lambda: float(next(ticks)))
    run = Run(vocab, config=config)

    assert run.failure_codes == ["system_fail", "system_fail"]
    assert "timeout" in run.state.failures[-1].detail
    assert run.state.report is not None and run.state.report.text == ""
