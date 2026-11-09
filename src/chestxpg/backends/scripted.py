"""Scripted backends: VLM, text LLM, classifier, guidance LLM and controller that return
scripted outputs instead of calling a model (decision 0007 amendment). They implement the
`backends` protocols and are used by the tests, the demo run and later dry runs. A run that
uses them is SIMULATED: its outputs are scripted, not model results.

Script items, per template ID (VLM) or per role (text LLM), are used in order and the last
one repeats:
- a dict: the parsed output (raw output = its JSON);
- `UNPARSABLE`: raw text that is not JSON (parsed None);
- `EMPTY`: an empty reply (raw "", parsed None), i.e. a refusal;
- an Exception: raised;
- a callable(request) -> one of the above (e.g. a writer that answers with the plan).

The guidance LLM and controller take scripted advice texts and actions (spec §4.3 two-step
DECIDE).
"""

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from chestxpg.backends.types import (
    CallMeta,
    ClassifierRequest,
    ClassifierResponse,
    ControllerContext,
    ControllerResponse,
    DecodingParams,
    GuidanceContext,
    GuidanceResponse,
    TextLLMRequest,
    TextLLMResponse,
    TextLLMRole,
    VLMFreeTextRequest,
    VLMFreeTextResponse,
    VLMRequest,
    VLMResponse,
)


def meta(tokens_in: int = 10, tokens_out: int = 5) -> CallMeta:
    return CallMeta(
        model_id="fake-model",
        model_revision="r0",
        decoding=DecodingParams(temperature=0),
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        latency_s=0.01,
    )


UNPARSABLE = "<<unparsable>>"
EMPTY = "<<empty>>"

Item = Any  # dict | str marker | Exception | Callable


def _resolve(item: Item, request: Any) -> tuple[str, dict[str, Any] | None]:
    if callable(item) and not isinstance(item, Exception):
        item = item(request)
    if isinstance(item, Exception):
        raise item
    if item == UNPARSABLE:
        return "the image shows {not json", None
    if item == EMPTY:
        return "", None
    assert isinstance(item, dict), item
    return json.dumps(item), item


def _next(script: list[Item], used: int) -> Item:
    return script[min(used, len(script) - 1)]


class ScriptedVLM:
    def __init__(self, scripts: Mapping[str, Sequence[Item]] | None = None) -> None:
        self.scripts = {k: list(v) for k, v in (scripts or {}).items()}
        self.requests: list[VLMRequest] = []
        self._used: dict[str, int] = {}

    def query(self, request: VLMRequest) -> VLMResponse:
        self.requests.append(request)
        key = request.template_id
        if key not in self.scripts:
            raise KeyError(f"no VLM script for template {key!r}")
        used = self._used.get(key, 0)
        self._used[key] = used + 1
        raw, parsed = _resolve(_next(self.scripts[key], used), request)
        return VLMResponse(raw_output=raw, parsed=parsed, meta=meta())


class ScriptedFreeTextVLM:
    """Arm A's free-text VLM: the scripted texts in call order, the last one repeating. `EMPTY`
    is an empty reply (a refusal); an Exception is raised."""

    def __init__(self, script: Sequence[str | Exception]) -> None:
        self.script = list(script)
        self.requests: list[VLMFreeTextRequest] = []

    def describe(self, request: VLMFreeTextRequest) -> VLMFreeTextResponse:
        self.requests.append(request)
        item = _next(self.script, len(self.requests) - 1)
        if isinstance(item, Exception):
            raise item
        text = "" if item == EMPTY else item
        return VLMFreeTextResponse(raw_output=text, meta=meta())


class ScriptedTextLLM:
    def __init__(self, scripts: Mapping[TextLLMRole, Sequence[Item]] | None = None) -> None:
        self.scripts = {k: list(v) for k, v in (scripts or {}).items()}
        self.requests: list[TextLLMRequest] = []
        self._used: dict[TextLLMRole, int] = {}

    def generate(self, request: TextLLMRequest) -> TextLLMResponse:
        self.requests.append(request)
        default: dict[TextLLMRole, Item] = {
            TextLLMRole.VERIFIER: {"flags": []},
            TextLLMRole.FINAL_CHECK: {
                "contradiction": False,
                "sentence_indices": [],
                "reason": "",
            },
        }
        script = self.scripts.get(request.role) or [default[request.role]]
        used = self._used.get(request.role, 0)
        self._used[request.role] = used + 1
        raw, parsed = _resolve(_next(script, used), request)
        return TextLLMResponse(raw_output=raw, parsed=parsed, meta=meta())

    def calls(self, role: TextLLMRole) -> list[TextLLMRequest]:
        return [r for r in self.requests if r.role is role]


class ScriptedClassifier:
    def __init__(self, probabilities: Mapping[str, float] | None = None) -> None:
        self.probabilities = dict(probabilities or {})
        self.requests: list[ClassifierRequest] = []

    def predict(self, request: ClassifierRequest) -> ClassifierResponse:
        self.requests.append(request)
        return ClassifierResponse(probabilities=self.probabilities, meta=meta())


def sentences_reply(sentences: Sequence[Any]) -> dict[str, Any]:
    """A writer reply from ReportSentence-like objects."""
    return {
        "sentences": [
            {"text": s.text, "entry_ids": list(s.entry_ids), "kind": s.kind.value}
            | ({"region": s.region} if s.region else {})
            for s in sentences
        ]
    }


def perfect_writer(
    plan: Callable[[TextLLMRequest], Sequence[Any]],
) -> Callable[[Any], dict[str, Any]]:
    """A writer that answers with exactly the code plan for the request's evidence."""

    def write(request: TextLLMRequest) -> dict[str, Any]:
        return sentences_reply(plan(request))

    return write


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
