"""Scripted backends with the shape of `chestxpg.models.ModelBackends`, for the smoke-script
tests (decision 0016): the demo run's normal region reads, the plan writer and a scripted
free-text VLM. The run they give is SIMULATED."""

from typing import Any

from chestxpg.backends.scripted import (
    UNPARSABLE,
    ScriptedClassifier,
    ScriptedController,
    ScriptedFreeTextVLM,
    ScriptedGuidance,
    ScriptedTextLLM,
    ScriptedVLM,
)
from chestxpg.backends.types import TextLLMRole
from chestxpg.executor import Backends
from chestxpg.executor.scripted import plan_writer
from chestxpg.tracing import BackendKind
from chestxpg.vocab import Vocabulary
from tests.fakes.runs import demo

FINDINGS = "zzsentinel free-text findings."


class ScriptedSmokeBackends:
    backend_kind = BackendKind.SCRIPTED.value

    def __init__(self, vocabulary: Vocabulary, *, unparsable: frozenset[str] = frozenset()):
        script = demo()
        scripts: dict[str, list[Any]] = {"quality_v1": [script.QUALITY]}
        for region, read in script._normal_reads(vocabulary).items():
            template = f"assess_region:{region}"
            scripts[template] = [UNPARSABLE] if template in unparsable else [read]
            scripts[f"{template}:strict"] = scripts[template]
        self.vlm = ScriptedVLM(scripts)
        self.free_text = ScriptedFreeTextVLM([FINDINGS])
        self.guidance = ScriptedGuidance(["Suggested action: none"])
        self.controller = ScriptedController(["proceed"])
        self.text_llm = ScriptedTextLLM({TextLLMRole.REPORT_WRITER: [plan_writer(vocabulary)]})
        self.classifier = ScriptedClassifier({})

    def executor_backends(self) -> Backends:
        return Backends(
            vlm=self.vlm,
            guidance=self.guidance,
            controller=self.controller,
            classifier=self.classifier,
            text_llm=self.text_llm,
        )

    def manifest_config(self) -> dict[str, Any]:
        vlm = {
            "model_id": "fake-model",
            "image_processor": {"class": "FakeImageProcessor", "settings": {}},
        }
        return {"models": {"vlm": vlm}, "templates": {"id": "scripted"}}

    def peak_gpu_memory_bytes(self) -> int | None:
        return None
