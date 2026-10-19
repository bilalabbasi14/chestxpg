"""Scripted VLM, text LLM and classifier for the node runners (decision 0010).

Script items, per template ID (VLM) or per role (text LLM), are used in order and the last
one repeats:
- a dict: the parsed output (raw output = its JSON);
- `UNPARSABLE`: raw text that is not JSON (parsed None);
- `EMPTY`: an empty reply (raw "", parsed None), i.e. a refusal;
- an Exception: raised;
- a callable(request) -> one of the above (e.g. a writer that answers with the plan).
"""

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from chestxpg.backends.types import (
    ClassifierRequest,
    ClassifierResponse,
    TextLLMRequest,
    TextLLMResponse,
    TextLLMRole,
    VLMRequest,
    VLMResponse,
)
from tests.fakes.backends import meta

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


class ScriptedTextLLM:
    def __init__(self, scripts: Mapping[TextLLMRole, Sequence[Item]] | None = None) -> None:
        self.scripts = {k: list(v) for k, v in (scripts or {}).items()}
        self.requests: list[TextLLMRequest] = []
        self._used: dict[TextLLMRole, int] = {}

    def generate(self, request: TextLLMRequest) -> TextLLMResponse:
        self.requests.append(request)
        default: dict[TextLLMRole, Item] = {
            TextLLMRole.VERIFIER: {"flags": []},
            TextLLMRole.FINAL_CHECK: {"contradictions": []},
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


def perfect_writer(plan: Callable[[TextLLMRequest], Sequence[Any]]) -> Callable[[Any], dict]:
    """A writer that answers with exactly the code plan for the request's evidence."""

    def write(request: TextLLMRequest) -> dict[str, Any]:
        return sentences_reply(plan(request))

    return write


def plan_writer(vocabulary: Any) -> Callable[[TextLLMRequest], dict[str, Any]]:
    """A writer that answers with the code plan for exactly what its request shows: the
    evidence (§5.1), the not_assessed regions and the quality flags."""
    from chestxpg.enums import Arm, RegionStatus, Split
    from chestxpg.executor.runners import plan_report
    from chestxpg.state import Quality, RegionState, State

    def write(request: TextLLMRequest) -> dict[str, Any]:
        regions = {
            r: RegionState(
                status=RegionStatus.NOT_ASSESSED
                if r in request.not_assessed_regions
                else RegionStatus.ASSESSED,
                queried_concepts=vocabulary.question_set(r).finding_concepts,
            )
            for r in vocabulary.region_ids()
        }
        state = State(
            study_id="writer",
            split=Split.DEV,
            arm=Arm.D,
            graph_id="writer",
            vocabulary_version="v",
            regions=regions,
            evidence=list(request.evidence),
            quality=Quality(flags=list(request.quality_flags)),
        )
        return sentences_reply(plan_report(state, vocabulary))

    return write
