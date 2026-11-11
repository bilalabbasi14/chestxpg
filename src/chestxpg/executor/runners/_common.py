"""Helpers shared by the runners: request hashing, logging a call, polarity, the region a
read belongs to (decision 0010), and flattening a generated reply schema (decision 0017)."""

import hashlib
from typing import Any

from pydantic import BaseModel

from chestxpg.backends.types import TextLLMResponse, VLMResponse
from chestxpg.enums import Assertion, Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.graph.models import AssessRegionNode
from chestxpg.state.models import State

DEFINITIONS = "$defs"
REF = "$ref"
LOCAL_REF = "#/$defs/"


def flat_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """`schema` with each local reference replaced by its definition, and no `$defs`: a
    model shown a schema with `$defs` echoed the block into its reply (decision 0017
    amendment 2026-11-12)."""
    definitions = schema.get(DEFINITIONS, {})

    def inline(node: Any) -> Any:
        if isinstance(node, list):
            return [inline(item) for item in node]
        if not isinstance(node, dict):
            return node
        out = {key: inline(value) for key, value in node.items() if key not in (DEFINITIONS, REF)}
        if REF in node:
            target = inline(definitions[str(node[REF]).removeprefix(LOCAL_REF)])
            out = {**target, **out}
        return out

    flat: dict[str, Any] = inline(schema)
    return flat


def input_hash(request: BaseModel) -> str:
    return hashlib.sha256(request.model_dump_json().encode("utf-8")).hexdigest()


def log_response(
    ctx: NodeContext,
    request: BaseModel,
    call_id: str,
    template_id: str,
    response: VLMResponse | TextLLMResponse,
    status: Outcome = Outcome.OK,
) -> None:
    ctx.log_call(
        call_id=call_id,
        template_id=template_id,
        input_hash=input_hash(request),
        raw_output=response.raw_output,
        parsed_output=response.parsed,
        meta=response.meta,
        status=status,
    )


def polarity(assertion: Assertion) -> str:
    """present_* -> present; absent; indeterminate -> uncertain (agreement is by polarity)."""
    if assertion in (Assertion.PRESENT_DEFINITE, Assertion.PRESENT_PROBABLE):
        return "present"
    return "absent" if assertion is Assertion.ABSENT else "uncertain"


def last_reading_region(ctx: NodeContext, state: State, concept: str) -> str | None:
    """The region of the most recent ASSESS_REGION visit on the path whose own question set
    asks `concept` (decision 0010 answer 1), or None."""
    nodes = {n.id: n for n in ctx.graph.nodes}
    for step in reversed(state.path):
        node = nodes.get(step.node_id)
        if isinstance(node, AssessRegionNode):
            for region in node.covers:
                if concept in ctx.vocabulary.question_set(region).finding_concepts:
                    return region
    return None
