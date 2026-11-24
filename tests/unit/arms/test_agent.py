"""Arm B, the no-graph agent (decision 0021), on scripted backends: the draft, the decision
steps under the cap, the tools, the revision, and the logs."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from chestxpg.arms.agent import (
    ACTIONS,
    AgentBackends,
    AgentManifest,
    AgentRules,
    AgentStudy,
    AgentTracer,
    load_agent_run,
    run_agent,
    zoom_answer,
    zoom_schema,
)
from chestxpg.backends.scripted import (
    EMPTY,
    ScriptedClassifier,
    ScriptedFreeTextVLM,
    ScriptedGuidance,
    ScriptedVLM,
    meta,
)
from chestxpg.backends.types import (
    AgentControllerContext,
    AgentControllerResponse,
    AgentGuidanceContext,
    AgentRevisionRequest,
    AgentZoomRequest,
    ControllerContext,
)
from chestxpg.enums import Arm, Assertion, FailureCode, Outcome, Side, Split

STUDY = AgentStudy(study_id="a" * 64, image_ref="img")
CROPS = {Side.LEFT: "crop:left", Side.RIGHT: "crop:right"}
DRAFT, REVISED = "The lungs are clear.", "Small left pleural effusion."


def rules(cap: int = 9, *, discard: bool = False) -> AgentRules:
    return AgentRules(
        max_calls=cap,
        crops=CROPS,
        thresholds={"Effusion": 0.75, "Edema": 0.6},
        advice_max_new_tokens=96,
        asserts_finding=lambda advice: discard,
        suggested_action=lambda advice: advice.rsplit(" ", 1)[-1] or None,
    )


class Controller:
    """Scripted (action, finding) pairs, the last repeating; an Exception is raised."""

    def __init__(self, script: Sequence[tuple[str, str] | Exception]) -> None:
        self.script = list(script)
        self.calls: list[tuple[ControllerContext, list[str]]] = []

    def choose(
        self, context: ControllerContext, admissible: Sequence[str]
    ) -> AgentControllerResponse:
        self.calls.append((context, list(admissible)))
        item = self.script[min(len(self.calls), len(self.script)) - 1]
        if isinstance(item, Exception):
            raise item
        action, finding = item
        return AgentControllerResponse(action=action, finding=finding, reason="r", meta=meta())


class Setup:
    def __init__(
        self,
        tmp: Path,
        controller: Sequence[tuple[str, str] | Exception],
        *,
        text: Sequence[str | Exception] = (DRAFT, REVISED),
        zoom: Sequence[Any] = ({"assertion": "present_probable", "side": "left"},),
        guidance: Sequence[str | Exception] = ("Check the left side. Suggested action: zoom_left",),
    ) -> None:
        self.vlm = ScriptedVLM({"arm_b_zoom_v1": list(zoom)})
        self.text = ScriptedFreeTextVLM(list(text))
        self.guidance = ScriptedGuidance(list(guidance))
        self.controller = Controller(controller)
        self.classifier = ScriptedClassifier({"Effusion": 0.8, "Edema": 0.1, "Hernia": 0.9})
        self.out = tmp / "run"

    def run(self, cap: int = 9, *, discard: bool = False) -> Any:
        backends = AgentBackends(
            vlm=self.vlm, free_text=self.text, guidance=self.guidance,
            controller=self.controller, classifier=self.classifier,
        )  # fmt: skip
        manifest = AgentManifest(run_id="run-b", arm=Arm.B, split=Split.PILOT)
        with AgentTracer(self.out, manifest) as tracer:
            (record,) = run_agent([STUDY], backends, rules(cap, discard=discard), tracer)
        return record


def test_two_tools_then_the_revision_within_the_cap(tmp_path: Path) -> None:
    setup = Setup(tmp_path, [("zoom_left", "pleural effusion"), ("second_read", "")])
    record = setup.run(cap=9)
    # draft 1 + two steps of guidance, controller and tool 6 + revision 1; a third step
    # (3 calls) and the revision cannot both be paid with 1 call left
    assert record.totals.calls == 8
    assert record.tools == ["zoom_left", "second_read"]
    assert record.steps == 2 and record.guidance_calls == 2
    assert (record.draft, record.findings, record.revised) == (DRAFT, REVISED, True)
    assert record.status is Outcome.OK and record.failures == []
    (zoom,) = setup.vlm.requests
    assert isinstance(zoom, AgentZoomRequest)
    assert (zoom.crop, zoom.finding_text) == ("crop:left", "pleural effusion")
    revision = setup.text.requests[-1]
    assert isinstance(revision, AgentRevisionRequest)
    assert revision.draft_text == DRAFT
    assert [r.tool for r in revision.tool_results] == ["zoom", "second_read"]
    assert revision.tool_results[0].assertion is Assertion.PRESENT_PROBABLE
    readings = {r.label: (r.probability, r.threshold) for r in revision.tool_results[1].readings}
    assert readings == {"Effusion": (0.8, 0.75), "Edema": (0.1, 0.6)}  # table labels only


def test_finish_at_the_first_step_keeps_the_draft_without_a_revision(tmp_path: Path) -> None:
    setup = Setup(tmp_path, [("finish", "")])
    record = setup.run()
    assert record.totals.calls == 3  # draft, guidance, controller
    assert (record.findings, record.revised, record.tools) == (DRAFT, False, [])
    assert len(setup.text.requests) == 1


def test_the_guidance_and_controller_see_the_draft_results_and_actions(tmp_path: Path) -> None:
    setup = Setup(tmp_path, [("zoom_right", "a nodule"), ("finish", "")])
    setup.run()
    first, second = setup.guidance.contexts
    assert isinstance(second, AgentGuidanceContext)
    assert first.draft_text == DRAFT and first.tool_results == []
    assert [r.finding for r in second.tool_results] == ["a nodule"]
    assert second.decoding.max_new_tokens == 96  # arm D's advice cap
    context, admissible = setup.controller.calls[0]
    assert isinstance(context, AgentControllerContext)
    assert admissible == list(ACTIONS)
    assert context.calls_remaining == 9 - 3 - 1  # draft, guidance, controller; the revision


def test_an_invalid_choice_or_a_zoom_without_a_finding_ends_the_loop(tmp_path: Path) -> None:
    for script in ([("look_again", "")], [("zoom_left", "")]):
        setup = Setup(tmp_path / str(len(script[0][0])), script)
        record = setup.run()
        assert record.tools == [] and record.findings == DRAFT
        assert record.failures == [FailureCode.INVALID_CHOICE]
        (step,) = load_agent_run(setup.out).steps
        assert step.chosen == "finish"


def test_advice_that_asserts_a_finding_is_discarded(tmp_path: Path) -> None:
    setup = Setup(tmp_path, [("finish", "")])
    record = setup.run(discard=True)
    assert FailureCode.ADVICE_DISCARDED in record.failures
    context, _ = setup.controller.calls[0]
    assert context.advice == ""
    (step,) = load_agent_run(setup.out).steps
    assert step.advice_discarded and step.advice.startswith("Check")


def test_failures_count_against_the_cap(tmp_path: Path) -> None:
    setup = Setup(
        tmp_path,
        [RuntimeError("controller down")],
        text=[RuntimeError("busy"), DRAFT],
        guidance=[RuntimeError("guidance down")],
    )
    record = setup.run()
    # draft twice (one failure), guidance (failed), controller (failed): the loop ends
    assert record.totals.calls == 4
    assert record.failures.count(FailureCode.SYSTEM_FAIL) == 3
    assert FailureCode.GUIDANCE_FAIL in record.failures
    assert record.findings == DRAFT


def test_a_draft_that_fails_twice_ends_the_study(tmp_path: Path) -> None:
    setup = Setup(tmp_path, [("finish", "")], text=[RuntimeError("busy")])
    record = setup.run()
    assert record.status is Outcome.ERROR and record.findings == ""
    assert record.totals.calls == 2 and record.steps == 0


def test_an_unusable_zoom_reply_is_no_answer_and_a_failed_revision_keeps_the_draft(
    tmp_path: Path,
) -> None:
    setup = Setup(
        tmp_path,
        [("zoom_left", "effusion"), ("finish", "")],
        text=[DRAFT, EMPTY],
        zoom=["<<unparsable>>"],
    )
    record = setup.run()
    (step, _) = load_agent_run(setup.out).steps
    assert step.result is not None and step.result.assertion is None
    assert FailureCode.PARSE_FAIL in record.failures
    assert (record.findings, record.revised) == (DRAFT, False)


def test_the_logs_hold_every_call_step_and_study(tmp_path: Path) -> None:
    setup = Setup(tmp_path, [("zoom_left", "effusion"), ("finish", "")])
    record = setup.run()
    run = load_agent_run(setup.out)
    assert run.manifest.arm is Arm.B and run.manifest.ended_at is not None
    assert [c.kind for c in run.calls] == [
        "draft", "guidance", "controller", "zoom", "guidance", "controller", "revision",
    ]  # fmt: skip
    assert len(run.calls) == record.totals.calls == 7
    assert [s.step for s in run.steps] == [1, 2]
    assert run.studies == [record.model_copy(update={"logged_at": run.studies[0].logged_at})]


def test_a_cap_too_small_for_a_draft_and_revision_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="cap"):
        Setup(tmp_path, [("finish", "")]).run(cap=1)


def test_the_zoom_schema_and_answers() -> None:
    schema = zoom_schema(Side.LEFT)
    assert schema["properties"]["side"] == {"enum": ["left"]}
    assert set(schema["properties"]["assertion"]["enum"]) == {
        "absent", "present_definite", "present_probable", "indeterminate",
    }  # fmt: skip
    assert zoom_answer({"assertion": "absent"}) is Assertion.ABSENT
    assert zoom_answer({"assertion": "not_seen"}) is None
    assert zoom_answer(None) is None


def test_only_arm_b_writes_an_agent_manifest() -> None:
    with pytest.raises(ValueError, match="arm B"):
        AgentManifest(run_id="r", arm=Arm.D, split=Split.PILOT)


def test_the_second_read_is_offered_once_per_study(tmp_path: Path) -> None:
    """Round 1 (decision 0021): its output cannot change, so it is not offered again."""
    setup = Setup(tmp_path, [("second_read", ""), ("second_read", "")])
    record = setup.run(cap=11)
    first, second = (admissible for _, admissible in setup.controller.calls[:2])
    assert "second_read" in first and "second_read" not in second
    advised = [c.available for c in setup.guidance.contexts[:2]]
    assert advised == [first, second]  # the guidance sees what the controller may choose
    assert record.tools == ["second_read"]
    assert record.failures == [FailureCode.INVALID_CHOICE]


def test_a_cap_of_11_pays_three_tools_and_the_revision(tmp_path: Path) -> None:
    setup = Setup(
        tmp_path, [("zoom_left", "effusion"), ("second_read", ""), ("zoom_right", "a nodule")]
    )
    record = setup.run(cap=11)
    assert record.tools == ["zoom_left", "second_read", "zoom_right"]
    assert record.totals.calls == 1 + 3 * 3 + 1 == 11
    assert record.revised
