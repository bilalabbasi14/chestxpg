"""The run's backends from one configuration (decision 0016).

One engine per distinct model: a model serving several roles is loaded once. The VLM serves
the graph arms' structured reads and arm A's single pass. The VLM and the text LLM render
with the run's vocabulary (decision 0017). Each text role gets its model's
engine; the text LLM sends each request to its role's model. The second-read classifier is
not built yet (§12.1, §20 #39): a placeholder gives no probabilities, so a SECOND_READ adds no
support, and the manifest says so.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from chestxpg.backends.types import (
    CallMeta,
    ClassifierRequest,
    ClassifierResponse,
    DecodingParams,
    TextLLMRole,
)
from chestxpg.executor import Backends
from chestxpg.models.config import BackendsConfig, ModelConfig, TextRole
from chestxpg.models.engine import Engine
from chestxpg.models.images import ImageStore
from chestxpg.models.loaders import load_engine as load_real_engine
from chestxpg.models.templates import TemplateSet
from chestxpg.models.text import ModelController, ModelGuidance, ModelTextLLM, RoleTextLLM
from chestxpg.models.vlm import ModelVLM
from chestxpg.tracing import BackendKind
from chestxpg.vocab.vocabulary import Vocabulary

CLASSIFIER_NOTE = "none (placeholder: no second-read classifier is built)"
_TEXT_ROLES = {
    TextLLMRole.VERIFIER: TextRole.VERIFIER,
    TextLLMRole.FINAL_CHECK: TextRole.FINAL_CHECK,
}


class NoClassifier:
    """The placeholder second-read classifier: no probabilities, so no support (§5.4)."""

    def predict(self, request: ClassifierRequest) -> ClassifierResponse:
        return ClassifierResponse(probabilities={}, meta=_NO_MODEL)


_NO_MODEL = CallMeta(
    model_id="none",
    model_revision="none",
    decoding=DecodingParams(temperature=0),
    tokens_in=0,
    tokens_out=0,
    latency_s=0.0,
)


@dataclass(frozen=True)
class ModelBackends:
    config: BackendsConfig
    templates: TemplateSet
    images: ImageStore
    vocabulary: Vocabulary
    vlm: ModelVLM
    guidance: ModelGuidance
    controller: ModelController
    text_llm: RoleTextLLM
    classifier: NoClassifier
    engines: dict[ModelConfig, Engine]
    backend_kind: str = BackendKind.MODEL.value

    @property
    def free_text(self) -> ModelVLM:
        """Arm A's single pass: the same VLM."""
        return self.vlm

    def engine_for(self, role: TextRole) -> Engine:
        return self.engines[self.config.model_for(role)]

    def executor_backends(self) -> Backends:
        return Backends(
            vlm=self.vlm,
            guidance=self.guidance,
            controller=self.controller,
            classifier=self.classifier,
            text_llm=self.text_llm,
        )

    def manifest_config(self) -> dict[str, Any]:
        """For the run manifest's `config`: every role's model, with what ran it and where
        its parts were placed (dtype is in the model's description), the VLM's image
        processor (class and settings; decision 0017 amendment 2026-11-13), the machine and
        the software (GPUs, driver and CUDA, package versions; decision 0018), the template
        set, and the classifier."""
        models = self.config.manifest()
        models["vlm"]["implementation"] = self.vlm.engine.implementation
        models["vlm"]["image_processor"] = self.vlm.engine.image_processor
        models["vlm"]["device_map"] = self.vlm.engine.device_map
        for role in TextRole:
            engine = self.engine_for(role)
            models[role.value]["implementation"] = engine.implementation
            models[role.value]["device_map"] = engine.device_map
        return {
            "models": models,
            "environment": self.vlm.engine.environment,
            "templates": {
                "id": self.templates.id,
                "status": self.templates.status,
                "sha256": self.templates.sha256,
            },
            "classifier": CLASSIFIER_NOTE,
        }

    def peak_gpu_memory_bytes(self) -> int | None:
        peaks = [p for e in self.engines.values() if (p := e.peak_gpu_memory_bytes()) is not None]
        return max(peaks) if peaks else None


def build_backends(
    config: BackendsConfig,
    templates: TemplateSet,
    images: ImageStore,
    vocabulary: Vocabulary,
    *,
    load_engine: Callable[[ModelConfig], Engine] = load_real_engine,
) -> ModelBackends:
    engines: dict[ModelConfig, Engine] = {}

    def engine(model: ModelConfig) -> Engine:
        if model not in engines:
            engines[model] = load_engine(model)
        return engines[model]

    vlm = ModelVLM(engine(config.vlm), templates, images.load, vocabulary)
    text = {
        llm_role: ModelTextLLM(engine(config.model_for(role)), templates, vocabulary)
        for llm_role, role in _TEXT_ROLES.items()
    }
    return ModelBackends(
        config=config,
        templates=templates,
        images=images,
        vocabulary=vocabulary,
        vlm=vlm,
        guidance=ModelGuidance(engine(config.model_for(TextRole.GUIDANCE)), templates),
        controller=ModelController(engine(config.model_for(TextRole.CONTROLLER)), templates),
        text_llm=RoleTextLLM(text),
        classifier=NoClassifier(),
        engines=engines,
    )
