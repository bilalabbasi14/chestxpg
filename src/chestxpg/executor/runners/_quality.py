"""QUALITY_CHECK runner (spec §3.2; decision 0010 answer 5, decision 0017 item 2).

The reply gives the four quality fields and `affected_regions`, the coverage regions whose
assessment image quality limits; regions outside the coverage are dropped. The fields are
stored as strings and the regions as `Quality.flags`. The verifier then hedges present_*
findings there (§5.3), and no negative is stated for those regions' concepts.
"""

from typing import Any

from chestxpg.backends.types import VLMRequest
from chestxpg.enums import Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.executor.runners._common import log_response
from chestxpg.executor.runners._config import DECODING, QUALITY_SCHEMA_ID, QUALITY_TEMPLATE_ID
from chestxpg.state.models import Quality, State
from chestxpg.vocab.vocabulary import Vocabulary

AFFECTED_REGIONS = "affected_regions"

# DRAFT(spec§3.2): the quality value lists (template design v0.1 open decision T1), adopted
# as drafted until PILOT shows unusable answers. A value off the list is still stored.
QUALITY_VALUES: dict[str, list[str]] = {
    "projection": ["PA", "AP", "unknown"],
    "rotation": ["none", "mild", "marked", "unknown"],
    "inspiration": ["adequate", "low", "unknown"],
    "penetration": ["adequate", "under", "over", "unknown"],
}
FIELDS = tuple(QUALITY_VALUES)


def quality_schema(vocabulary: Vocabulary) -> dict[str, Any]:
    """`quality_v1`: the four fields with their value lists, and the affected regions out
    of the vocabulary's coverage regions."""
    properties: dict[str, Any] = {name: {"enum": values} for name, values in QUALITY_VALUES.items()}
    properties[AFFECTED_REGIONS] = {
        "type": "array",
        "items": {"enum": vocabulary.region_ids()},
        "uniqueItems": True,
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


class QualityRunner:
    """Stores the quality fields and the affected regions."""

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
            output_schema=quality_schema(ctx.vocabulary),
            decoding=DECODING,
        )
        response = ctx.backends.vlm.query(request)
        parsed = response.parsed
        if not isinstance(parsed, dict):
            log_response(ctx, request, call_id, QUALITY_TEMPLATE_ID, response, Outcome.PARSE_FAIL)
            return state, Outcome.PARSE_FAIL
        log_response(ctx, request, call_id, QUALITY_TEMPLATE_ID, response)
        coverage = set(state.regions)
        affected = parsed.get(AFFECTED_REGIONS)
        new = state.model_copy(deep=True)
        new.quality = Quality(
            **{name: str(parsed[name]) for name in FIELDS if parsed.get(name) is not None},
            flags=[r for r in affected if r in coverage] if isinstance(affected, list) else [],
        )
        return new, Outcome.OK
