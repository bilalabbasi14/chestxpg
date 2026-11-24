"""Arm B's prompt fields and controller reply (decision 0021): the draft and the check results
rendered with the arm-B set's own fragments, the zoom's free-text finding, and a controller
schema that also names the finding. Arms D/F's fields and schemas are unchanged."""

from typing import Any

import pytest

from chestxpg.backends.types import (
    AgentControllerContext,
    AgentGuidanceContext,
    AgentRevisionRequest,
    AgentZoomRequest,
    ClassifierReading,
    ControllerContext,
    DecodingParams,
    GuidanceContext,
    StateSummary,
    ToolResult,
    VLMFreeTextRequest,
)
from chestxpg.enums import Assertion, Side
from chestxpg.models import TemplateError, load_template_set
from chestxpg.models.fields import (
    controller_fields,
    free_text_fields,
    guidance_fields,
    tool_results_text,
    vlm_fields,
)
from chestxpg.models.parsing import (
    agent_controller_schema,
    controller_schema,
    parse_agent_controller,
)
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH

ZERO = DecodingParams(temperature=0)
SET = load_template_set(REPO_ROOT / "config" / "templates" / "arm_b_v1.yaml")
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
SUMMARY = StateSummary(regions={})
ACTIONS = ["zoom_left", "zoom_right", "second_read", "finish"]
RESULTS = [
    ToolResult(tool="zoom", side=Side.LEFT, finding="pleural effusion", assertion=Assertion.ABSENT),
    ToolResult(tool="zoom", side=Side.RIGHT, finding="a nodule"),
    ToolResult(
        tool="second_read",
        readings=[
            ClassifierReading(label="Edema", probability=0.71, threshold=0.6),
            ClassifierReading(label="Effusion", probability=0.2, threshold=0.75),
        ],
    ),
]


def test_check_results_are_rendered_with_the_sets_fragments() -> None:
    assert tool_results_text(RESULTS, SET).splitlines() == [
        "- zoom_left, pleural effusion: absent",
        "- zoom_right, a nodule: no usable answer",
        "- second_read:",
        "  Edema: probability 0.71, at or above its threshold 0.60",
        "  Effusion: probability 0.20, below its threshold 0.75",
    ]
    assert tool_results_text([], SET) == "None yet."


def _render(template_id: str, fields: Any) -> str:
    return SET.render(template_id, fields).user


def _guidance(available: list[str]) -> AgentGuidanceContext:
    return AgentGuidanceContext(
        call_id="g", template_id="arm_b_guidance_v1", current_node="step 1",
        state_summary=SUMMARY, draft_text="The lungs are clear.", tool_results=RESULTS[:1],
        available=available, decoding=ZERO,
    )  # fmt: skip


def test_guidance_sees_the_tools_the_draft_and_the_results() -> None:
    text = _render("arm_b_guidance_v1", guidance_fields(_guidance(ACTIONS), SET))
    assert text.count("zoom_right / zoom_left") == 1  # one line for both sides
    assert "- second_read:" in text and "- finish:" in text
    assert "The lungs are clear." in text
    assert "- zoom_left, pleural effusion: absent" in text


def test_guidance_lists_only_the_tools_still_available() -> None:
    """Round 2 (decision 0021): after the second read has run it is not listed."""
    available = ["zoom_left", "zoom_right", "finish"]
    fields = guidance_fields(_guidance(available), SET)
    assert "second_read" not in fields["tool_descriptions"]
    assert fields["tool_descriptions"].splitlines()[0].startswith("- zoom_right / zoom_left")


def test_the_controller_schema_names_the_finding_for_arm_b_only() -> None:
    agent = AgentControllerContext(
        call_id="c", template_id="arm_b_controller_v1", state_summary=SUMMARY,
        advice="Check the left side.", calls_remaining=5, draft_text="Draft.", decoding=ZERO,
    )  # fmt: skip
    fields = controller_fields(agent, ACTIONS, SET)
    assert '"finding"' in fields["output_schema"]
    assert "Draft." in _render("arm_b_controller_v1", fields)
    assert agent_controller_schema(ACTIONS)["properties"]["action"]["enum"] == ACTIONS
    plain = ControllerContext(
        call_id="c", template_id="controller_v1", state_summary=SUMMARY, advice="",
        calls_remaining=5, decoding=ZERO,
    )  # fmt: skip
    assert "finding" not in controller_schema(["proceed"])["properties"]
    assert '"finding"' not in controller_fields(plain, ["proceed"], SET)["output_schema"]
    with pytest.raises(TemplateError):
        controller_fields(plain, ["proceed"], SET)["draft"]


def test_a_graph_arms_guidance_has_no_draft() -> None:
    context = GuidanceContext(
        call_id="g", template_id="guidance_v1", current_node="d", state_summary=SUMMARY,
        subgraph_hops=[[]], decoding=ZERO,
    )  # fmt: skip
    with pytest.raises(TemplateError):
        guidance_fields(context, SET)["draft"]


def test_the_zoom_asks_about_arm_bs_own_finding() -> None:
    request = AgentZoomRequest(
        call_id="z", template_id="arm_b_zoom_v1", image_ref="i", crop="crop:left",
        output_schema_id="arm_b_zoom", output_schema={"type": "object"},
        finding_text="a left apical pneumothorax", decoding=ZERO,
    )  # fmt: skip
    text = _render("arm_b_zoom_v1", vlm_fields(request, VOCAB, SET))
    assert "Is there a left apical pneumothorax in this image?" in text
    assert "patient's left hemithorax" in text


def test_the_revision_sees_the_draft_and_the_results() -> None:
    request = AgentRevisionRequest(
        call_id="r", template_id="arm_b_revise_v1", image_ref="i", draft_text="Draft text.",
        tool_results=RESULTS, decoding=ZERO,
    )  # fmt: skip
    text = _render("arm_b_revise_v1", free_text_fields(request, SET))
    assert "Draft text." in text and "- second_read:" in text
    plain = VLMFreeTextRequest(
        call_id="a", template_id="arm_b_draft_v1", image_ref="i", decoding=ZERO
    )
    assert dict(free_text_fields(plain, SET)) == {}


@pytest.mark.parametrize(
    ("raw", "parsed"),
    [
        (
            '{"action": "zoom_left", "finding": " effusion ", "reason": "r"}',
            ("zoom_left", "effusion", "r"),
        ),
        ('{"action": "finish", "finding": "", "reason": "done"}', ("finish", "", "done")),
        ('{"action": "zoom_left", "reason": "r"}', ("zoom_left", "", "r")),
        ('{"action": 3}', ("", "", "")),
        ("not json", ("", "", "")),
    ],
)
def test_the_agent_controller_reply_is_read(raw: str, parsed: tuple[str, str, str]) -> None:
    assert parse_agent_controller(raw) == parsed
