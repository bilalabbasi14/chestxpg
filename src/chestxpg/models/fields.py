"""The fields a template may use, built from the request alone (spec v0.7 §4.2, §5.1; decision
0016). What a role may see is what its request type carries; call IDs, image references and
decoding are not content. Structured values are JSON (sorted keys), lists keep their order,
free text is as given.
"""

import json
from collections.abc import Sequence
from typing import Any

from chestxpg.backends.types import (
    ControllerContext,
    GuidanceContext,
    TextLLMRequest,
    VLMFreeTextRequest,
    VLMRequest,
)

FULL_IMAGE = "full_image"  # the graph's name for the uncropped input (§3.1)


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _dump(model: Any) -> Any:
    return model.model_dump(mode="json") if model is not None else None


def vlm_fields(request: VLMRequest) -> dict[str, str]:
    return {
        "image_input": request.crop or FULL_IMAGE,
        "finding_concepts": _json(request.finding_concepts),
        "yes_no_concepts": _json(request.yes_no_concepts),
        "output_schema_id": request.output_schema_id,
        "output_schema": _json(request.output_schema),
        "quality_flags": _json(request.quality_flags),
    }


def free_text_fields(request: VLMFreeTextRequest) -> dict[str, str]:
    """Arm A sees the image and the template only."""
    return {}


def guidance_fields(context: GuidanceContext) -> dict[str, str]:
    return {
        "state_summary": _json(_dump(context.state_summary)),
        "recent_steps": _json([_dump(s) for s in context.recent_steps]),
        "subgraph_hops": _json(context.subgraph_hops),
        "tool_descriptions": _json(context.tool_descriptions),
    }


def controller_fields(context: ControllerContext, admissible: Sequence[str]) -> dict[str, str]:
    return {
        "state_summary": _json(_dump(context.state_summary)),
        "advice": context.advice,
        "calls_remaining": str(context.calls_remaining),
        "admissible": _json(list(admissible)),
    }


def text_fields(request: TextLLMRequest) -> dict[str, str]:
    return {
        "role": request.role.value,
        "evidence": _json([_dump(e) for e in request.evidence]),
        "not_assessed_regions": _json(request.not_assessed_regions),
        "quality_flags": _json(request.quality_flags),
        "report": _json(_dump(request.report)),
        "output_schema_id": request.output_schema_id or "",
    }
