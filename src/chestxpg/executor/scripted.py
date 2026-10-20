"""Helpers for runs on scripted backends (decision 0007 amendment): a `Backends` bundle with
scripted or stub defaults, and a report writer that answers with the code plan. They live in
`executor` because they build executor types (`Backends`, `plan_report`); the scripted
models themselves are in `chestxpg.backends.scripted`."""

from collections.abc import Callable
from typing import Any

from chestxpg.backends import StubClassifier, StubTextLLM, StubVLM
from chestxpg.backends.protocols import VLM, Classifier, TextLLM
from chestxpg.backends.scripted import ScriptedController, ScriptedGuidance, sentences_reply
from chestxpg.backends.types import TextLLMRequest
from chestxpg.enums import Arm, RegionStatus, Split
from chestxpg.executor.interface import Backends
from chestxpg.executor.runners import plan_report
from chestxpg.state import Quality, RegionState, State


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


def plan_writer(vocabulary: Any) -> Callable[[TextLLMRequest], dict[str, Any]]:
    """A writer that answers with the code plan for exactly what its request shows: the
    evidence (§5.1), the not_assessed regions and the quality flags."""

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
