"""Model backend protocols (spec §2). Signatures only; no model calls in this repo."""

from collections.abc import Sequence
from typing import Protocol

from chestxpg.backends.types import (
    ClassifierRequest,
    ClassifierResponse,
    ControllerContext,
    ControllerResponse,
    GuidanceContext,
    GuidanceResponse,
    RefinerRequest,
    RefinerResponse,
    TextLLMRequest,
    TextLLMResponse,
    VLMFreeTextRequest,
    VLMFreeTextResponse,
    VLMRequest,
    VLMResponse,
)


class VLM(Protocol):
    """Perception: one question on the full image or a crop; never sees other answers."""

    def query(self, request: VLMRequest) -> VLMResponse: ...


class FreeTextVLM(Protocol):
    """Arm A's single pass: findings from the full image as free text (spec §9.1). A separate
    protocol, so that the graph arms' VLM keeps its structured requests only."""

    def describe(self, request: VLMFreeTextRequest) -> VLMFreeTextResponse: ...


class GuidanceLLM(Protocol):
    """Psi: writes procedural advice from the local subgraph; never sees the image."""

    def generate(self, context: GuidanceContext) -> GuidanceResponse: ...


class Controller(Protocol):
    """Chooses one action from the admissible set; sees the advice, not the graph."""

    def choose(
        self, context: ControllerContext, admissible: Sequence[str]
    ) -> ControllerResponse: ...


class Classifier(Protocol):
    """Second-read classifier: per-label probabilities on the full image."""

    def predict(self, request: ClassifierRequest) -> ClassifierResponse: ...


class TextLLM(Protocol):
    """Report writer, verifier LLM call and final-check LLM call (same local text LLM)."""

    def generate(self, request: TextLLMRequest) -> TextLLMResponse: ...


class Refiner(Protocol):
    """Evolution's refiner (spec v0.8 §7.3): one operation set per call, as JSON."""

    def propose(self, request: RefinerRequest) -> RefinerResponse: ...
