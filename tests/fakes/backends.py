"""Scripted guidance LLM and controller (spec §4.3 two-step DECIDE)."""

from collections.abc import Sequence

from chestxpg.backends import StubClassifier, StubTextLLM, StubVLM
from chestxpg.backends.protocols import VLM, Classifier, TextLLM
from chestxpg.backends.types import (
    CallMeta,
    ControllerContext,
    ControllerResponse,
    DecodingParams,
    GuidanceContext,
    GuidanceResponse,
)
from chestxpg.executor import Backends


def meta(tokens_in: int = 10, tokens_out: int = 5) -> CallMeta:
    return CallMeta(
        model_id="fake-model",
        model_revision="r0",
        decoding=DecodingParams(temperature=0),
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        latency_s=0.01,
    )


class ScriptedGuidance:
    """Returns the scripted advice texts in order; an Exception item is raised instead.
    After the script runs out it repeats the last item."""

    def __init__(self, script: Sequence[str | Exception] = ("Suggested action: none",)) -> None:
        self.script = list(script)
        self.contexts: list[GuidanceContext] = []

    def generate(self, context: GuidanceContext) -> GuidanceResponse:
        self.contexts.append(context)
        item = self.script[min(len(self.contexts), len(self.script)) - 1]
        if isinstance(item, Exception):
            raise item
        return GuidanceResponse(advice_text=item, meta=meta())


class ScriptedController:
    """Chooses the scripted actions in order (repeating the last); an Exception item is
    raised. `None` picks the first admissible action that is not `proceed`."""

    def __init__(self, script: Sequence[str | Exception | None] = (None,)) -> None:
        self.script = list(script)
        self.calls: list[tuple[ControllerContext, list[str]]] = []

    def choose(self, context: ControllerContext, admissible: Sequence[str]) -> ControllerResponse:
        self.calls.append((context, list(admissible)))
        item = self.script[min(len(self.calls), len(self.script)) - 1]
        if isinstance(item, Exception):
            raise item
        action = item if item is not None else next(a for a in admissible if a != "proceed")
        return ControllerResponse(action=action, reason="scripted", meta=meta())


def make_backends(
    guidance: ScriptedGuidance | None = None,
    controller: ScriptedController | None = None,
    *,
    vlm: VLM | None = None,
    text_llm: TextLLM | None = None,
    classifier: Classifier | None = None,
) -> Backends:
    return Backends(
        vlm=vlm or StubVLM(),
        guidance=guidance or ScriptedGuidance(),
        controller=controller or ScriptedController(),
        classifier=classifier or StubClassifier(),
        text_llm=text_llm or StubTextLLM(),
    )
