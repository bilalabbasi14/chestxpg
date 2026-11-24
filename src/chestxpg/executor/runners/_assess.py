"""ASSESS_REGION runner: request, retry, per-item parsing, recording (spec §3.2, §4.5,
§5.2; decisions 0004, 0005, 0007 Q3, 0010)."""

from typing import Any

from chestxpg.backends.types import VLMRequest, VLMResponse
from chestxpg.enums import Assertion, FailureCode, Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.executor.runners._common import log_response
from chestxpg.executor.runners._config import DECODING, STRICT_SUFFIX
from chestxpg.executor.runners._items import ItemParser
from chestxpg.graph.models import AssessRegionNode
from chestxpg.state.models import Conflict, ConflictStatus, EvidenceEntry, State
from chestxpg.state.rules import DropReason, record_region_answer
from chestxpg.validation import INPUT_CROP_SIDES

# the conflict a findings present_* and a yes/no absent for one concept make (0004 note)
FINDING_VS_YES_NO = "finding_vs_yes_no"
PRESENT = (Assertion.PRESENT_DEFINITE, Assertion.PRESENT_PROBABLE)


class AssessRunner:
    """One region read of the node's covered regions."""

    def __init__(self, ctx: NodeContext, other_placeholders: frozenset[str] = frozenset()) -> None:
        self.ctx = ctx
        self.other_placeholders = other_placeholders

    def run(self, state: State) -> tuple[State, Outcome]:
        ctx = self.ctx
        node = ctx.node
        assert isinstance(node, AssessRegionNode)
        vocab = ctx.vocabulary
        crop_side = INPUT_CROP_SIDES[node.input]
        question_sets = [vocab.question_set(r) for r in node.covers]
        merged = vocab.merged_question_set(node.covers)
        schema = vocab.region_output_schema(node.covers, crop_side=crop_side)
        asks_yes_no = any(qs.yes_no_concepts for qs in question_sets)

        parsed: dict[str, Any] | None = None
        call_id = ""
        outcome = Outcome.PARSE_FAIL
        for attempt in range(node.max_calls):  # 1 call + 1 stricter retry (§5.2)
            template = node.prompt_template + (STRICT_SUFFIX if attempt else "")
            call_id = ctx.new_call_id()
            request = VLMRequest(
                call_id=call_id,
                template_id=template,
                image_ref=ctx.study.image_ref,
                crop=None if crop_side is None else node.input,
                finding_concepts=merged.finding_concepts,
                yes_no_concepts=merged.yes_no_concepts,
                output_schema_id=node.output_schema,
                output_schema=schema,
                quality_flags=list(state.quality.flags),
                decoding=DECODING,
            )
            response = ctx.backends.vlm.query(request)
            outcome = _classify(response, asks_yes_no)
            log_response(ctx, request, call_id, template, response, outcome)
            if outcome is Outcome.OK:
                parsed = response.parsed
                break
        if parsed is None:
            return state, outcome  # the executor marks the region not_assessed (§5.2)

        items = ItemParser(
            vocab,
            {qs.region: qs for qs in question_sets},
            schema,
            crop_side,
            other_placeholders=self.other_placeholders,
        ).parse(parsed)
        for code, detail in items.drops:
            ctx.report_failure(code, detail)
        for detail in items.coerced:
            ctx.report_failure(FailureCode.ATTRIBUTE_COERCED, detail)
        result = record_region_answer(
            state,
            node.id,
            node.covers,
            question_sets,
            items.answers,
            call_id,
            input=node.input,
            vocab=vocab,
            crop_side=crop_side,
        )
        for dropped in result.dropped:
            code = (
                FailureCode.CONCEPT_UNMAPPED
                if dropped.reason is DropReason.CONCEPT_NOT_IN_SET
                else FailureCode.PARSE_FAIL
            )
            ctx.report_failure(code, f"item: {dropped.reason.value}: {dropped.answer.concept}")
        new = result.state
        added = new.evidence[len(state.evidence) :]
        new.conflicts = [*new.conflicts, *_finding_vs_yes_no(added)]
        return new, Outcome.OK


def _classify(response: VLMResponse, asks_yes_no: bool) -> Outcome:
    """ok, unparsable or refused (§5.2). An empty reply from a node that asks yes/no
    questions is a refusal (decision 0007 Q3); without them it is "nothing found".
    A node that asks no yes/no question may leave the yes/no list out: its prompt has no
    questions block (decision 0017 amendment 2026-11-12)."""
    if not response.raw_output.strip():
        return Outcome.REFUSED
    parsed = response.parsed
    if not isinstance(parsed, dict) or not isinstance(parsed.get("findings"), list):
        return Outcome.PARSE_FAIL
    yes_no = parsed.get("yes_no") if "yes_no" in parsed or asks_yes_no else []
    if not isinstance(yes_no, list):
        return Outcome.PARSE_FAIL
    if asks_yes_no and not parsed["findings"] and not yes_no:
        return Outcome.REFUSED
    return Outcome.OK


def _finding_vs_yes_no(added: list[EvidenceEntry]) -> list[Conflict]:
    """One conflict per (region, concept) with a present_* finding and an absent answer in
    the same call: both entries stay, linked for the verifier."""
    conflicts: list[Conflict] = []
    keys = dict.fromkeys((e.region, e.concept) for e in added)
    for region, concept in keys:
        same = [e for e in added if (e.region, e.concept) == (region, concept)]
        present = [e.entry_id for e in same if e.assertion in PRESENT]
        absent = [e.entry_id for e in same if e.assertion is Assertion.ABSENT]
        if present and absent:
            conflicts.append(
                Conflict(
                    entry_ids=[*present, *absent],
                    type=FINDING_VS_YES_NO,
                    status=ConflictStatus.OPEN,
                )
            )
    return conflicts
