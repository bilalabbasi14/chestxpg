"""The refiner backend (spec v0.8 §7.3; decision 0024): the `Refiner` protocol on a text model's
engine. It renders the request's graph, library, statistics and rejection memory as JSON
into the template the request names; the prompt text is the template set's. Text only: no
image ever reaches it (I3).
"""

import json
from typing import Any

from chestxpg.backends.types import RefinerRequest, RefinerResponse
from chestxpg.models.calls import run_call
from chestxpg.models.engine import Engine
from chestxpg.models.fields import Fields
from chestxpg.models.parsing import parse_json_object
from chestxpg.models.templates import TemplateSet

NO_REJECTIONS = "refiner_no_rejections"
RETRY = "refiner_retry"
RETRY_TOO_LONG = "refiner_retry_too_long"  # the previous reply was cut off at the output cap
TOO_LONG = "too_long"
NO_IMAGES: tuple[()] = ()


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def refiner_fields(request: RefinerRequest, templates: TemplateSet) -> Fields:
    def rejections() -> str:
        if not request.rejections:
            return templates.fragment(NO_REJECTIONS)
        return "\n".join(_json(r) for r in request.rejections)

    def retry_note() -> str:
        if request.retry_code is None:
            return ""
        if request.retry_code == TOO_LONG:
            return templates.fragment(RETRY_TOO_LONG)
        return templates.fragment(RETRY, {"reason": request.retry_code})

    return Fields(
        {
            "graph": lambda: _json(request.graph),
            "library": lambda: _json(request.library),
            "statistics": lambda: _json(request.statistics),
            "rejections": rejections,
            "retry_note": retry_note,
            "output_schema": lambda: _json(request.output_schema),
        }
    )


class ModelRefiner:
    def __init__(self, engine: Engine, templates: TemplateSet) -> None:
        self.engine = engine
        self.templates = templates

    def propose(self, request: RefinerRequest) -> RefinerResponse:
        generation, meta = run_call(
            self.engine,
            self.templates,
            request.template_id,
            refiner_fields(request, self.templates),
            NO_IMAGES,
            request.decoding,
        )
        return RefinerResponse(
            raw_output=generation.text, parsed=parse_json_object(generation.text), meta=meta
        )
