"""The runners' backend boundary (spec §4.2, §12.3; B2.4): a model call whose backend raises
returns no response, so the runner cannot report it. The call is logged here instead, with
status `error` and no output, before the exception propagates; the executor then traces it
and counts it toward the attempt's budget and the study totals, with the calls the runner
reported before. Guidance and controller calls are made, and logged, by the executor."""

from chestxpg.backends.protocols import VLM, Classifier, TextLLM
from chestxpg.backends.types import (
    CallMeta,
    ClassifierRequest,
    ClassifierResponse,
    DecodingParams,
    TextLLMRequest,
    TextLLMResponse,
    VLMRequest,
    VLMResponse,
)
from chestxpg.enums import Outcome
from chestxpg.executor._decide import UNAVAILABLE
from chestxpg.executor.interface import Backends, NodeContext
from chestxpg.executor.runners._common import input_hash
from chestxpg.executor.runners._config import SECOND_READ_TEMPLATE_ID

# a classifier has no decoding; the failed call's record still needs one
NO_DECODING = DecodingParams(temperature=0)


def _log_failed(
    ctx: NodeContext,
    request: VLMRequest | TextLLMRequest | ClassifierRequest,
    template_id: str,
    decoding: DecodingParams,
) -> None:
    ctx.log_call(
        call_id=request.call_id,
        template_id=template_id,
        input_hash=input_hash(request),
        raw_output="",
        parsed_output=None,
        meta=CallMeta(
            model_id=UNAVAILABLE,
            model_revision=UNAVAILABLE,
            decoding=decoding,
            tokens_in=0,
            tokens_out=0,
            latency_s=0,
        ),
        status=Outcome.ERROR,
    )


class _LoggedVLM:
    def __init__(self, inner: VLM, ctx: NodeContext) -> None:
        self.inner = inner
        self.ctx = ctx

    def query(self, request: VLMRequest) -> VLMResponse:
        try:
            return self.inner.query(request)
        except Exception:
            _log_failed(self.ctx, request, request.template_id, request.decoding)
            raise


class _LoggedTextLLM:
    def __init__(self, inner: TextLLM, ctx: NodeContext) -> None:
        self.inner = inner
        self.ctx = ctx

    def generate(self, request: TextLLMRequest) -> TextLLMResponse:
        try:
            return self.inner.generate(request)
        except Exception:
            _log_failed(self.ctx, request, request.template_id, request.decoding)
            raise


class _LoggedClassifier:
    def __init__(self, inner: Classifier, ctx: NodeContext) -> None:
        self.inner = inner
        self.ctx = ctx

    def predict(self, request: ClassifierRequest) -> ClassifierResponse:
        try:
            return self.inner.predict(request)
        except Exception:
            _log_failed(self.ctx, request, SECOND_READ_TEMPLATE_ID, NO_DECODING)
            raise


def log_failed_calls(ctx: NodeContext) -> None:
    """Give the runner of this visit backends that log a call which raises."""
    b = ctx.backends
    ctx.backends = Backends(
        vlm=_LoggedVLM(b.vlm, ctx),
        guidance=b.guidance,
        controller=b.controller,
        classifier=_LoggedClassifier(b.classifier, ctx),
        text_llm=_LoggedTextLLM(b.text_llm, ctx),
    )
