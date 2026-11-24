"""The VLM backend (spec v0.7 §2, §3.2, §9.1; decision 0016): Qwen2.5-VL or MedGemma behind
the existing `VLM` protocol, and the free-text single pass of arm A behind `FreeTextVLM`.

A structured read gets the full image or the request's hemithorax crop, and the template
named by the request rendered with the request's question sets, schema and quality flags,
named with the vocabulary's display names (decision 0017). The
raw reply is returned untruncated with the first JSON object in it, or None; the runners parse
it item by item. The single pass gets the full image and its template, and nothing is parsed.
"""

from collections.abc import Callable
from typing import Any

from chestxpg.backends.types import (
    VLMFreeTextRequest,
    VLMFreeTextResponse,
    VLMRequest,
    VLMResponse,
)
from chestxpg.models.calls import run_call
from chestxpg.models.engine import Engine
from chestxpg.models.fields import free_text_fields, vlm_fields
from chestxpg.models.parsing import parse_json_object
from chestxpg.models.templates import TemplateSet
from chestxpg.vocab.vocabulary import Vocabulary

ImageLoader = Callable[[str, str | None], Any]  # (image_ref, crop) -> image


class ModelVLM:
    def __init__(
        self,
        engine: Engine,
        templates: TemplateSet,
        load_image: ImageLoader,
        vocabulary: Vocabulary,
    ) -> None:
        if not engine.model.is_vision:
            raise ValueError(f"{engine.model.model_id!r} is not a vision model")
        self.engine = engine
        self.templates = templates
        self.vocabulary = vocabulary
        self._load_image = load_image

    def query(self, request: VLMRequest) -> VLMResponse:
        image = self._load_image(request.image_ref, request.crop)
        generation, meta = run_call(
            self.engine,
            self.templates,
            request.template_id,
            vlm_fields(request, self.vocabulary, self.templates),
            [image],
            request.decoding,
        )
        return VLMResponse(
            raw_output=generation.text, parsed=parse_json_object(generation.text), meta=meta
        )

    def describe(self, request: VLMFreeTextRequest) -> VLMFreeTextResponse:
        image = self._load_image(request.image_ref, None)
        generation, meta = run_call(
            self.engine,
            self.templates,
            request.template_id,
            free_text_fields(request, self.templates),
            [image],
            request.decoding,
        )
        return VLMFreeTextResponse(raw_output=generation.text, meta=meta)
