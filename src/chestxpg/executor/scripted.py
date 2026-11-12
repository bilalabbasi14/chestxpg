"""Helpers for runs on scripted backends (decision 0007 amendment): a `Backends` bundle with
scripted or stub defaults. It lives in `executor` because it builds an executor type
(`Backends`); the scripted models themselves are in `chestxpg.backends.scripted`. No writer
is scripted: the report is rendered in code (spec v0.7.3 W-1)."""

from chestxpg.backends import StubClassifier, StubTextLLM, StubVLM
from chestxpg.backends.protocols import VLM, Classifier, TextLLM
from chestxpg.backends.scripted import ScriptedController, ScriptedGuidance
from chestxpg.executor.interface import Backends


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
