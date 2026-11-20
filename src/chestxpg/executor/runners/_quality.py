"""QUALITY_CHECK runner (spec §3.2; decision 0010 answer 5 and amendment 2026-11-20,
decision 0017 item 2).

The reply gives the four quality fields and `affected_regions`: one `{"region", "reason"}`
object per coverage region whose assessment image quality limits, the reason from a fixed list.
The fields are stored as strings and the flagged regions, once each, as `Quality.flags`; the
reasons stay in the call log. A region outside the coverage is dropped. A coverage region
without a reason on the list, such as a bare region ID, is not flagged and is logged
`quality_flag_without_reason`. The verifier then hedges present_* findings in flagged regions
(§5.3), and no negative is stated for those regions' concepts.

In advisory mode (`QualityFlagUse.ADVISORY`, decision 0010 amendment 2026-11-20) each flag with a
reason is logged `quality_flag_not_applied` ("<region>: <reason>") and none is stored, so
nothing downstream acts on it.
"""

from typing import Any

from chestxpg.backends.types import VLMRequest
from chestxpg.enums import FailureCode, Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.executor.runners._common import log_response
from chestxpg.executor.runners._config import (
    DECODING,
    QUALITY_SCHEMA_ID,
    QUALITY_TEMPLATE_ID,
    QualityFlagUse,
)
from chestxpg.state.models import Quality, State
from chestxpg.vocab.vocabulary import Vocabulary

AFFECTED_REGIONS = "affected_regions"
REGION, REASON = "region", "reason"

# DRAFT(spec§3.2): the quality value lists (template design v0.1 open decision T1), adopted
# as drafted until PILOT shows unusable answers. A value off the list is still stored.
QUALITY_VALUES: dict[str, list[str]] = {
    "projection": ["PA", "AP", "unknown"],
    "rotation": ["none", "mild", "marked", "unknown"],
    "inspiration": ["adequate", "low", "unknown"],
    "penetration": ["adequate", "under", "over", "unknown"],
}
FIELDS = tuple(QUALITY_VALUES)
# DRAFT(spec§3.2): why a region's assessment is limited (decision 0010 amendment 2026-11-20).
# A flag needs one of these; a flag without one is ignored.
QUALITY_REASONS = ("cut_off", "overlying_object", "rotation", "exposure", "motion")


def quality_schema(vocabulary: Vocabulary) -> dict[str, Any]:
    """`quality_v1`: the four fields with their value lists, and the affected regions, each
    a coverage region of the vocabulary with a reason from the list."""
    properties: dict[str, Any] = {name: {"enum": values} for name, values in QUALITY_VALUES.items()}
    flag = {
        "type": "object",
        "additionalProperties": False,
        "required": [REGION, REASON],
        "properties": {
            REGION: {"enum": vocabulary.region_ids()},
            REASON: {"enum": list(QUALITY_REASONS)},
        },
    }
    properties[AFFECTED_REGIONS] = {"type": "array", "items": flag, "uniqueItems": True}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


class QualityRunner:
    """Stores the quality fields and, unless advisory, the affected regions."""

    def __init__(self, ctx: NodeContext, use: QualityFlagUse = QualityFlagUse.HEDGE) -> None:
        self.ctx = ctx
        self.use = use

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
        flags, without_reason = _flags(parsed.get(AFFECTED_REGIONS), set(state.regions))
        for region in without_reason:
            ctx.report_failure(FailureCode.QUALITY_FLAG_WITHOUT_REASON, region)
        if self.use is QualityFlagUse.ADVISORY:
            for region, reason in flags:
                ctx.report_failure(FailureCode.QUALITY_FLAG_NOT_APPLIED, f"{region}: {reason}")
            flags = []
        new = state.model_copy(deep=True)
        new.quality = Quality(
            **{name: str(parsed[name]) for name in FIELDS if parsed.get(name) is not None},
            flags=[region for region, _ in flags],
        )
        return new, Outcome.OK


def _flags(affected: object, coverage: set[str]) -> tuple[list[tuple[str, str]], list[str]]:
    """The coverage regions flagged with a reason on the list, once each in reply order, with
    the first such reason; and one coverage region per flag without such a reason. Anything
    naming no coverage region is dropped."""
    flags: list[tuple[str, str]] = []
    without_reason: list[str] = []
    for item in affected if isinstance(affected, list) else []:
        region = item.get(REGION) if isinstance(item, dict) else item
        if not isinstance(region, str) or region not in coverage:
            continue
        reason = item.get(REASON) if isinstance(item, dict) else None
        if isinstance(reason, str) and reason in QUALITY_REASONS:
            if region not in {flagged for flagged, _ in flags}:
                flags.append((region, reason))
        else:
            without_reason.append(region)
    return flags, without_reason
