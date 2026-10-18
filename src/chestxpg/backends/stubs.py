"""Stub backends. Phase 0: every method raises NotImplementedError."""

from collections.abc import Sequence

from chestxpg.backends.protocols import VLM, Classifier, Controller, GuidanceLLM, TextLLM
from chestxpg.backends.types import (
    ClassifierRequest,
    ClassifierResponse,
    ControllerContext,
    ControllerResponse,
    GuidanceContext,
    GuidanceResponse,
    TextLLMRequest,
    TextLLMResponse,
    VLMRequest,
    VLMResponse,
)


class StubVLM(VLM):
    def query(self, request: VLMRequest) -> VLMResponse:
        raise NotImplementedError


class StubGuidanceLLM(GuidanceLLM):
    def generate(self, context: GuidanceContext) -> GuidanceResponse:
        raise NotImplementedError


class StubController(Controller):
    def choose(self, context: ControllerContext, admissible: Sequence[str]) -> ControllerResponse:
        raise NotImplementedError


class StubClassifier(Classifier):
    def predict(self, request: ClassifierRequest) -> ClassifierResponse:
        raise NotImplementedError


class StubTextLLM(TextLLM):
    def generate(self, request: TextLLMRequest) -> TextLLMResponse:
        raise NotImplementedError
