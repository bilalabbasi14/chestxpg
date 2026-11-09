"""One model call: render, generate, describe (decision 0016). Shared by the VLM and the text
backends, so that every call reports the same §12.3 fields the same way.

Decoding is the request's (temperature 0 except PROBE, §9.2), with its seed. The token cap is
the model's `max_new_tokens`, or the request's when that is lower (the advice cap, §4.3). The
template's system part goes to the engine as the system message (decision 0017). The
metadata records what was applied: the model ID and pinned revision, the quantisation and
dtype, the decoding with the cap used, tokens in and out, latency, GPU-seconds when the engine
has them, and the rendered template's hash.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from chestxpg.backends.types import CallMeta, DecodingParams
from chestxpg.models.engine import Engine, Generation
from chestxpg.models.templates import TemplateSet


def applied_decoding(requested: DecodingParams, model_cap: int) -> DecodingParams:
    cap = requested.max_new_tokens
    return DecodingParams(
        temperature=requested.temperature,
        max_new_tokens=model_cap if cap is None else min(cap, model_cap),
        seed=requested.seed,
    )


def run_call(
    engine: Engine,
    templates: TemplateSet,
    template_id: str,
    fields: Mapping[str, str],
    images: Sequence[Any],
    requested: DecodingParams,
) -> tuple[Generation, CallMeta]:
    """Render first, so that a missing template fails before any generation."""
    prompt = templates.render(template_id, fields)
    decoding = applied_decoding(requested, engine.model.max_new_tokens)
    assert decoding.max_new_tokens is not None
    generation = engine.generate(
        prompt.user,
        images,
        system=prompt.system,
        max_new_tokens=decoding.max_new_tokens,
        temperature=decoding.temperature,
        seed=decoding.seed,
    )
    meta = CallMeta(
        model_id=engine.model.model_id,
        model_revision=engine.model.revision,
        quantisation=engine.model.precision,
        decoding=decoding,
        tokens_in=generation.tokens_in,
        tokens_out=generation.tokens_out,
        latency_s=generation.latency_s,
        gpu_seconds=generation.gpu_seconds,
        template_hash=prompt.template_sha256,
    )
    return generation, meta
