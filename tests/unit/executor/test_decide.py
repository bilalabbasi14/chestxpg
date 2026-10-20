"""DECIDE: admissible set, PG two-step guidance + controller, invalid choice, guidance
failure and discarded advice (spec §4.3, §5.2; decision 0007)."""

import pytest

from chestxpg.backends.scripted import ScriptedController, ScriptedGuidance
from chestxpg.vocab import Vocabulary
from tests.fakes.runners import ScriptedRunners, Visit
from tests.unit.executor.conftest import PLEURAL_FLUID, Run

ADVICE = "Consider a repeated read before moving on.\nSuggested action: probe_pleura"


def _with_fluid() -> ScriptedRunners:
    """assess_pleura records indeterminate pleural fluid, so decide_pleura may PROBE."""
    return ScriptedRunners({"assess_pleura": [Visit(evidence=[PLEURAL_FLUID])]})


def _decide_calls(run: Run, node_id: str) -> list[str]:
    return [r.template_id for r in run.tracer.calls if r.node_id == node_id]


def test_decide_with_only_proceed_makes_no_model_calls(vocab: Vocabulary) -> None:
    run = Run(vocab)

    assert run.guidance.contexts == [] and run.controller.calls == []
    decide_records = [d for d in run.tracer.decisions if d.decision_node == "decide_pleura"]
    (record,) = decide_records
    assert record.admissible == ["proceed"]
    assert (record.chosen_action, record.guidance_input_hash, record.advice_text) == (
        "proceed",
        None,
        "",
    )
    assert _decide_calls(run, "decide_pleura") == []
    assert len(run.tracer.decisions) == 4  # one per DECIDE visit


def test_decide_with_options_makes_one_guidance_and_one_controller_call(
    vocab: Vocabulary,
) -> None:
    run = Run(
        vocab,
        runners=_with_fluid(),
        guidance=ScriptedGuidance([ADVICE]),
        controller=ScriptedController(["probe_pleura"]),
    )

    assert len(run.guidance.contexts) == 1
    assert len(run.controller.calls) == 1
    _, admissible = run.controller.calls[0]
    assert admissible == ["probe_pleura", "proceed"]
    assert run.path[7:10] == ["decide_pleura", "probe_pleura", "decide_pleura"]
    assert len(_decide_calls(run, "decide_pleura")) == 2  # guidance + controller

    record = next(d for d in run.tracer.decisions if d.decision_node == "decide_pleura")
    assert record.admissible == ["probe_pleura", "proceed"]
    assert record.suggested_action == "probe_pleura"
    assert record.chosen_action == "probe_pleura"
    assert record.adherence is True
    assert record.discarded is False
    assert record.guidance_input_hash is not None
    assert record.advice_text == ADVICE


def test_adherence_false_when_the_controller_ignores_the_suggestion(vocab: Vocabulary) -> None:
    run = Run(
        vocab,
        runners=_with_fluid(),
        guidance=ScriptedGuidance([ADVICE]),
        controller=ScriptedController(["proceed"]),
    )
    record = next(d for d in run.tracer.decisions if d.decision_node == "decide_pleura")

    assert (record.chosen_action, record.adherence) == ("proceed", False)
    assert "probe_pleura" not in run.path


def test_guidance_sees_subgraph_summary_and_last_three_steps(vocab: Vocabulary) -> None:
    run = Run(vocab, runners=_with_fluid(), guidance=ScriptedGuidance([ADVICE]))
    (context,) = run.guidance.contexts

    # the last 3 steps before this decision (w = 3, §4.3)
    assert [s.node_id for s in context.recent_steps] == [
        "assess_lung_left",
        "decide_lung_left",
        "assess_pleura",
    ]
    assert context.subgraph_hops is not None and len(context.subgraph_hops) == 2
    assert any("repeated read" in text for text in context.subgraph_hops[0])
    assert context.state_summary.regions["pleura"].value == "assessed"
    assert [e.concept for e in context.state_summary.entries] == ["PLEURAL_FLUID"]


def test_controller_never_sees_the_graph(vocab: Vocabulary) -> None:
    run = Run(vocab, runners=_with_fluid(), guidance=ScriptedGuidance([ADVICE]))
    (context, _) = run.controller.calls[0]

    assert "subgraph" not in type(context).model_fields
    assert context.advice == ADVICE


def test_invalid_controller_choice_means_proceed(vocab: Vocabulary) -> None:
    run = Run(
        vocab,
        runners=_with_fluid(),
        guidance=ScriptedGuidance([ADVICE]),
        controller=ScriptedController(["assess_nowhere"]),
    )
    record = next(d for d in run.tracer.decisions if d.decision_node == "decide_pleura")

    assert record.chosen_action == "proceed"
    assert record.adherence is False
    assert "probe_pleura" not in run.path
    assert "invalid_choice" in run.failure_codes


def test_controller_error_means_proceed(vocab: Vocabulary) -> None:
    run = Run(
        vocab,
        runners=_with_fluid(),
        guidance=ScriptedGuidance([ADVICE]),
        controller=ScriptedController([RuntimeError("controller down")]),
    )

    assert "probe_pleura" not in run.path
    assert run.failure_codes == ["invalid_choice"]
    assert run.path[-1] == "end"


def test_guidance_failure_gives_empty_advice(vocab: Vocabulary) -> None:
    run = Run(
        vocab,
        runners=_with_fluid(),
        guidance=ScriptedGuidance([RuntimeError("guidance down")]),
        controller=ScriptedController(["probe_pleura"]),
    )
    (context, _) = run.controller.calls[0]
    record = next(d for d in run.tracer.decisions if d.decision_node == "decide_pleura")

    assert context.advice == ""
    assert (record.advice_text, record.suggested_action, record.adherence) == ("", None, None)
    assert run.failure_codes == ["guidance_fail"]
    assert len(_decide_calls(run, "decide_pleura")) == 2  # the failed call still counts


@pytest.mark.parametrize(
    "advice",
    [
        "There is free air in the right lung.\nSuggested action: probe_pleura",
        "Pleural fluid is present on the left, so probe.\nSuggested action: probe_pleura",
        "No evidence of an enlarged heart.\nSuggested action: none",
    ],
)
def test_advice_asserting_a_finding_is_discarded(vocab: Vocabulary, advice: str) -> None:
    run = Run(
        vocab,
        runners=_with_fluid(),
        guidance=ScriptedGuidance([advice]),
        controller=ScriptedController(["proceed"]),
    )
    (context, _) = run.controller.calls[0]
    record = next(d for d in run.tracer.decisions if d.decision_node == "decide_pleura")

    assert context.advice == ""
    assert record.discarded is True
    assert (record.suggested_action, record.adherence) == (None, None)
    assert record.advice_text == advice  # logged as received
    assert run.failure_codes == ["advice_discarded"]


def test_procedural_advice_mentioning_a_concept_is_kept(vocab: Vocabulary) -> None:
    advice = "A repeated read can settle uncertain fluid.\nSuggested action: probe_pleura"
    run = Run(vocab, runners=_with_fluid(), guidance=ScriptedGuidance([advice]))
    (context, _) = run.controller.calls[0]

    assert context.advice == advice
    assert run.failure_codes == []


def test_suggested_none_gives_no_adherence(vocab: Vocabulary) -> None:
    run = Run(
        vocab,
        runners=_with_fluid(),
        guidance=ScriptedGuidance(["Either is fine.\nSuggested action: none"]),
        controller=ScriptedController(["probe_pleura"]),
    )
    record = next(d for d in run.tracer.decisions if d.decision_node == "decide_pleura")

    assert (record.suggested_action, record.adherence) == (None, None)
