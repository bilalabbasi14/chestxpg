"""ZOOM, PROBE and SECOND_READ runners (spec §3.2, §5.1, §5.3; decision 0010 answers 1, 6).

Their results attach as `support` on existing entries, never as duplicate entries. A
ZOOM/PROBE result about a concept with no matching entry is a new present_* or
indeterminate entry (never absent), in the region of the last ASSESS_REGION that asks the
concept. The VLM never sees the prior answer (§5.1). The classifier never adds entries.
"""

import json
import math
from collections import Counter
from typing import Any

from chestxpg.backends.types import ClassifierRequest, DecodingParams, VLMRequest
from chestxpg.enums import Assertion, Outcome, Side, Zone
from chestxpg.executor.interface import NodeContext
from chestxpg.executor.runners._common import (
    input_hash,
    last_reading_region,
    log_response,
    polarity,
)
from chestxpg.executor.runners._config import (
    DECODING,
    PROBE_TEMPLATE_PREFIX,
    SECOND_READ_TEMPLATE_ID,
    TARGETED_SCHEMA_ID,
    ZOOM_TEMPLATE_PREFIX,
    RunnerConfig,
)
from chestxpg.graph.models import ProbeNode, SecondReadNode, ZoomNode
from chestxpg.state.models import (
    Conflict,
    ConflictStatus,
    EvidenceEntry,
    State,
    Support,
    SupportSource,
)
from chestxpg.validation import INPUT_CROP_SIDES

# DRAFT(spec§3.2): targeted_answer_v2: one assertion about one concept, optional side.
TARGETED_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["assertion"],
    "properties": {
        "assertion": {"enum": [a.value for a in Assertion]},
        "side": {"enum": [s.value for s in Side]},
    },
}

# DRAFT(spec§5.3): split-probe threshold: agreement needs >= 80% of the k answers (k=5: 4;
# k=3: 3), as §10.5's 4/5 (decision 0010 answer 6).
PROBE_AGREEMENT = 0.8
PROBE_SPLIT = "probe_split"
SEVERITY_NA = "n/a"


def _targeted(parsed: Any) -> tuple[Assertion, Side | None] | None:
    """(assertion, side) from a targeted answer, or None if unparsable."""
    if not isinstance(parsed, dict) or parsed.get("assertion") not in {a.value for a in Assertion}:
        return None
    side = parsed.get("side")
    if side is not None and side not in {s.value for s in Side}:
        return None
    return Assertion(parsed["assertion"]), Side(side) if side is not None else None


def _new_entry(
    ctx: NodeContext,
    state: State,
    concept: str,
    assertion: Assertion,
    side: Side,
    call_id: str,
    source: SupportSource,
    node_input: str,
) -> EvidenceEntry | None:
    """Answer 1: a present_*/indeterminate read about a concept no entry records."""
    if assertion is Assertion.ABSENT:
        return None
    region = last_reading_region(ctx, state, concept)
    if region is None:
        return None
    allowed = ctx.vocabulary.allowed_sides(region, concept)
    if side.value not in allowed:
        side = Side(allowed[0]) if len(allowed) == 1 else Side.NA
    return EvidenceEntry(
        entry_id=f"{call_id}:0",
        concept=concept,
        assertion=assertion,
        side=side,
        zone=Zone.NA,
        severity=SEVERITY_NA,
        region=region,
        source_node=ctx.node.id,
        input=node_input,
        call_id=call_id,
        support=[
            Support(source=source, agrees=True, assertion=assertion, side=side, call_id=call_id)
        ],
    )


def _with_support(state: State, ids: set[str], make: Any) -> State:
    new = state.model_copy(deep=True)
    new.evidence = [
        e.replace(support=[*e.support, make(e)]) if e.entry_id in ids else e for e in new.evidence
    ]
    return new


class ZoomRunner:
    """Targeted crop read of one concept."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        ctx = self.ctx
        node = ctx.node
        assert isinstance(node, ZoomNode)
        crop_side = INPUT_CROP_SIDES.get(node.crop)
        call_id = ctx.new_call_id()
        template = ZOOM_TEMPLATE_PREFIX + node.concept
        request = VLMRequest(
            call_id=call_id,
            template_id=template,
            image_ref=ctx.study.image_ref,
            crop=node.crop,
            finding_concepts=[node.concept],  # one targeted question, no prior answer
            output_schema_id=TARGETED_SCHEMA_ID,
            output_schema=TARGETED_SCHEMA,
            decoding=DECODING,
        )
        response = ctx.backends.vlm.query(request)
        read = _targeted(response.parsed)
        if read is None:
            log_response(ctx, request, call_id, template, response, Outcome.PARSE_FAIL)
            return state, Outcome.PARSE_FAIL
        log_response(ctx, request, call_id, template, response)
        assertion, side = read
        read_side = side or crop_side or Side.NA
        sides = {crop_side, Side.NA, Side.BILATERAL} if crop_side else set(Side)
        matched = {
            e.entry_id for e in state.evidence if e.concept == node.concept and e.side in sides
        }
        if matched:
            return _with_support(
                state,
                matched,
                lambda e: Support(
                    source=SupportSource.VLM_CROP,
                    agrees=polarity(assertion) == polarity(e.assertion),
                    assertion=assertion,
                    side=read_side,
                    call_id=call_id,
                ),
            ), Outcome.OK
        added = _new_entry(
            ctx,
            state,
            node.concept,
            assertion,
            read_side,
            call_id,
            SupportSource.VLM_CROP,
            node.crop,
        )
        if added is None:
            return state, Outcome.OK
        new = state.model_copy(deep=True)
        new.evidence = [*new.evidence, added]
        return new, Outcome.OK


class ProbeRunner:
    """The same targeted question k times at temperature > 0 (§3.2, §9.2)."""

    def __init__(self, ctx: NodeContext, config: RunnerConfig) -> None:
        self.ctx = ctx
        self.config = config

    def run(self, state: State) -> tuple[State, Outcome]:
        ctx = self.ctx
        node = ctx.node
        assert isinstance(node, ProbeNode)
        template = PROBE_TEMPLATE_PREFIX + node.concept
        decoding = DecodingParams(temperature=self.config.probe_temperature)
        answers: list[Assertion] = []
        call_id = ""
        for _ in range(node.k):
            call_id = ctx.new_call_id()
            request = VLMRequest(
                call_id=call_id,
                template_id=template,
                image_ref=ctx.study.image_ref,
                finding_concepts=[node.concept],
                output_schema_id=TARGETED_SCHEMA_ID,
                output_schema=TARGETED_SCHEMA,
                decoding=decoding,
            )
            response = ctx.backends.vlm.query(request)
            read = _targeted(response.parsed)
            log_response(
                ctx,
                request,
                call_id,
                template,
                response,
                Outcome.OK if read else Outcome.PARSE_FAIL,
            )
            if read is not None:
                answers.append(read[0])
        if not answers:
            return state, Outcome.PARSE_FAIL

        votes = Counter(polarity(a) for a in answers)
        majority, count = votes.most_common(1)[0]
        agreed = count >= math.ceil(PROBE_AGREEMENT * node.k)
        typical = Counter(a for a in answers if polarity(a) == majority).most_common(1)[0][0]
        matched = {e.entry_id for e in state.evidence if e.concept == node.concept}
        if matched:
            new = _with_support(
                state,
                matched,
                lambda e: Support(
                    source=SupportSource.PROBE,
                    agrees=agreed and majority == polarity(e.assertion),
                    assertion=typical if agreed else None,
                    call_id=call_id,
                ),
            )
            if not agreed:  # split answers -> a conflict for the verifier (§5.3)
                new.conflicts = [
                    *new.conflicts,
                    Conflict(
                        entry_ids=[e.entry_id for e in state.evidence if e.entry_id in matched],
                        type=PROBE_SPLIT,
                        status=ConflictStatus.OPEN,
                    ),
                ]
            return new, Outcome.OK
        if not agreed:
            return state, Outcome.OK
        added = _new_entry(
            ctx, state, node.concept, typical, Side.NA, call_id, SupportSource.PROBE, "full_image"
        )
        if added is None:
            return state, Outcome.OK
        new = state.model_copy(deep=True)
        new.evidence = [*new.evidence, added]
        return new, Outcome.OK


class SecondReadRunner:
    """Classifier read; label -> concept table with fixed thresholds (§20 #39 open). Its
    reading is support only, and only on entries of the node's target concepts (decision
    0019): agreement or disagreement, never a new entry. On an
    `indeterminate` entry it is neutral (`agrees` None): a classifier "no" does not support
    an uncertain read, as ZOOM treats indeterminate as its own polarity (§5.4, V7-12)."""

    def __init__(self, ctx: NodeContext, config: RunnerConfig) -> None:
        self.ctx = ctx
        self.config = config

    def run(self, state: State) -> tuple[State, Outcome]:
        ctx = self.ctx
        node = ctx.node
        assert isinstance(node, SecondReadNode)
        targets = set(node.concepts)
        table = self.config.classifier_table or {}
        call_id = ctx.new_call_id()
        request = ClassifierRequest(call_id=call_id, image_ref=ctx.study.image_ref)
        response = ctx.backends.classifier.predict(request)
        ctx.log_call(
            call_id=call_id,
            template_id=SECOND_READ_TEMPLATE_ID,
            input_hash=input_hash(request),
            raw_output=json.dumps(response.probabilities, sort_keys=True),
            parsed_output=dict(response.probabilities),
            meta=response.meta,
        )
        verdicts: dict[str, bool] = {}
        for label, mapping in table.items():
            probability = response.probabilities.get(label)
            if probability is not None and mapping.concept in targets:
                verdicts[mapping.concept] = probability >= mapping.threshold
        ids = {e.entry_id for e in state.evidence if e.concept in verdicts}
        if not ids:
            return state, Outcome.OK
        return _with_support(
            state,
            ids,
            lambda e: Support(
                source=SupportSource.CLASSIFIER,
                agrees=None
                if e.assertion is Assertion.INDETERMINATE
                else verdicts[e.concept] == (polarity(e.assertion) == "present"),
                assertion=Assertion.PRESENT_DEFINITE if verdicts[e.concept] else Assertion.ABSENT,
                call_id=call_id,
            ),
        ), Outcome.OK
