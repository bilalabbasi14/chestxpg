"""The run's backends from one configuration (decision 0016).

One engine per distinct model: a model serving several roles is loaded once. The VLM serves
the graph arms' structured reads and arm A's single pass. The VLM and the text LLM render
with the run's vocabulary (decision 0017). Each text role gets its model's
engine; the text LLM sends each request to its role's model. The second-read classifier is
the configured TorchXRayVision weights, loaded after their hash check (decision 0019); without
one, a placeholder gives no probabilities, so a SECOND_READ adds no support, and the manifest
says so. Given the classifier label table, every label in it must be one the weights give.
Another template set can run on the same loaded models (`with_templates`, decision 0020).
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from chestxpg.backends.types import (
    CallMeta,
    ClassifierRequest,
    ClassifierResponse,
    DecodingParams,
    TextLLMRole,
)
from chestxpg.executor import Backends
from chestxpg.executor.runners import ClassifierLabel
from chestxpg.models.classifier import ClassifierModel, XrvClassifier, load_xrv
from chestxpg.models.config import BackendsConfig, ClassifierConfig, ModelConfig, TextRole
from chestxpg.models.engine import Engine
from chestxpg.models.errors import ModelConfigError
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
    classifier: NoClassifier | XrvClassifier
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
        set, and the classifier (its pinned weights and the labels it gives, never its
        folder; decision 0019)."""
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
            "classifier": self._classifier_record(),
        }

    def _classifier_record(self) -> str | dict[str, Any]:
        if not isinstance(self.classifier, XrvClassifier):
            return CLASSIFIER_NOTE
        environment = self.vlm.engine.environment or {}
        version = (environment.get("packages") or {}).get(self.classifier.config.library)
        return {
            **self.classifier.config.describe(),
            "library_version": version,
            "labels": list(self.classifier.labels),
        }

    def with_templates(self, templates: TemplateSet) -> "ModelBackends":
        """The same engines and classifier, already loaded, prompting with `templates`
        (decision 0020: several template sets on one model)."""
        return replace(
            self,
            templates=templates,
            **_prompted(self.config, templates, self.images, self.vocabulary, self.engines),
        )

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
    load_classifier: Callable[[ClassifierConfig], ClassifierModel] = load_xrv,
    classifier_table: Mapping[str, ClassifierLabel] | None = None,
) -> ModelBackends:
    """`classifier_table`, when given, is checked against the labels the classifier gives:
    a label it does not give would never support anything, so it is an error."""
    engines: dict[ModelConfig, Engine] = {}

    def engine(model: ModelConfig) -> Engine:
        if model not in engines:
            engines[model] = load_engine(model)
        return engines[model]

    for needed in (config.vlm, *(config.model_for(role) for role in TextRole)):
        engine(needed)
    classifier: NoClassifier | XrvClassifier = NoClassifier()
    if config.classifier is not None:
        model = load_classifier(config.classifier)
        if classifier_table is not None:
            missing = sorted(set(classifier_table) - set(model.labels))
            if missing:
                raise ModelConfigError(
                    f"classifier table: labels {missing} are not outputs of the weights "
                    f"{config.classifier.weights!r}"
                )
        classifier = XrvClassifier(model, images.load, config.classifier)
    return ModelBackends(
        config=config,
        templates=templates,
        images=images,
        vocabulary=vocabulary,
        classifier=classifier,
        engines=engines,
        **_prompted(config, templates, images, vocabulary, engines),
    )


def _prompted(
    config: BackendsConfig,
    templates: TemplateSet,
    images: ImageStore,
    vocabulary: Vocabulary,
    engines: Mapping[ModelConfig, Engine],
) -> dict[str, Any]:
    """The prompted backends on the loaded engines: each role's model's engine."""
    text = {
        llm_role: ModelTextLLM(engines[config.model_for(role)], templates, vocabulary)
        for llm_role, role in _TEXT_ROLES.items()
    }
    return {
        "vlm": ModelVLM(engines[config.vlm], templates, images.load, vocabulary),
        "guidance": ModelGuidance(engines[config.model_for(TextRole.GUIDANCE)], templates),
        "controller": ModelController(engines[config.model_for(TextRole.CONTROLLER)], templates),
        "text_llm": RoleTextLLM(text),
    }
