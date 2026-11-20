"""Scripted backends with the shape of `chestxpg.models.ModelBackends`, for the smoke-script
tests (decision 0016): the demo run's normal region reads, the plan writer and a scripted
free-text VLM. The run they give is SIMULATED. Another template set gives the same
scripted backends, recording that set in the manifest (decision 0020). `quality` replaces the
demo's quality reply, which flags no region."""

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
from chestxpg.executor import Backends
from chestxpg.models import TemplateSet
from chestxpg.tracing import BackendKind
from chestxpg.vocab import Vocabulary
from tests.fakes.runs import demo

FINDINGS = "zzsentinel free-text findings."


class ScriptedSmokeBackends:
    backend_kind = BackendKind.SCRIPTED.value

    def __init__(
        self,
        vocabulary: Vocabulary,
        *,
        unparsable: frozenset[str] = frozenset(),
        templates: TemplateSet | None = None,
        quality: dict[str, Any] | None = None,
    ):
        self.vocabulary, self.unparsable, self.templates = vocabulary, unparsable, templates
        self.quality = quality
        script = demo()
        scripts: dict[str, list[Any]] = {"quality_v1": [quality or script.QUALITY]}
        for region, read in script._normal_reads(vocabulary).items():
            template = f"assess_region:{region}"
            scripts[template] = [UNPARSABLE] if template in unparsable else [read]
            scripts[f"{template}:strict"] = scripts[template]
        self.vlm = ScriptedVLM(scripts)
        self.free_text = ScriptedFreeTextVLM([FINDINGS])
        self.guidance = ScriptedGuidance(["Suggested action: none"])
        self.controller = ScriptedController(["proceed"])
        self.text_llm = ScriptedTextLLM()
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
        templates = {"id": self.templates.id if self.templates else "scripted"}
        return {"models": {"vlm": vlm}, "templates": templates}

    def with_templates(self, templates: TemplateSet) -> "ScriptedSmokeBackends":
        return ScriptedSmokeBackends(
            self.vocabulary, unparsable=self.unparsable, templates=templates, quality=self.quality
        )

    def peak_gpu_memory_bytes(self) -> int | None:
        return None
