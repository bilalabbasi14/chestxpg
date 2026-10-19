"""Helpers shared by the runners: request hashing, logging a call, polarity, the region a
read belongs to (decision 0010)."""

import hashlib

from pydantic import BaseModel

from chestxpg.backends.types import TextLLMResponse, VLMResponse
from chestxpg.enums import Assertion, Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.graph.models import AssessRegionNode
from chestxpg.state.models import State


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
