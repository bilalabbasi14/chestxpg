"""QUALITY_CHECK runner (spec §3.2; decision 0010 answer 5).

`quality_v1` is undefined (decision 0003): the four quality fields are stored as strings,
and `flags` holds the coverage regions the read says are affected. The verifier then hedges
present_* findings there (§5.3), and no negative is stated for those regions' concepts.
"""

from typing import Any

from chestxpg.backends.types import VLMRequest
from chestxpg.enums import Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.executor.runners._common import log_response
from chestxpg.executor.runners._config import DECODING, QUALITY_SCHEMA_ID, QUALITY_TEMPLATE_ID
from chestxpg.state.models import Quality, State

FIELDS = ("projection", "rotation", "inspiration", "penetration")

# DRAFT(spec§3.2): quality_v1 output schema: four free strings and a list of affected
# coverage regions.
QUALITY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        **{name: {"type": "string"} for name in FIELDS},
        "flags": {"type": "array", "items": {"type": "string"}},
    },
}


class QualityRunner:
    """Stores the quality fields and region flags."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        ctx = self.ctx
        call_id = ctx.new_call_id()
        request = VLMRequest(
            call_id=call_id,
            template_id=QUALITY_TEMPLATE_ID,
            image_ref=ctx.study.image_ref,
            output_schema_id=QUALITY_SCHEMA_ID,
            output_schema=QUALITY_SCHEMA,
            decoding=DECODING,
        )
        response = ctx.backends.vlm.query(request)
        parsed = response.parsed
        if not isinstance(parsed, dict):
            log_response(ctx, request, call_id, QUALITY_TEMPLATE_ID, response, Outcome.PARSE_FAIL)
            return state, Outcome.PARSE_FAIL
        log_response(ctx, request, call_id, QUALITY_TEMPLATE_ID, response)
        coverage = set(state.regions)
        flags = parsed.get("flags")
        new = state.model_copy(deep=True)
        new.quality = Quality(
            **{name: str(parsed[name]) for name in FIELDS if parsed.get(name) is not None},
            flags=[f for f in flags if f in coverage] if isinstance(flags, list) else [],
        )
        return new, Outcome.OK
