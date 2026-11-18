"""Real model backends (spec v0.7 §2, §9.1, §9.2, §12.1, §12.3; decision 0016): the VLM
(Qwen2.5-VL or MedGemma) and the text models behind the existing backend protocols, with
pinned configurations, template sets, images and crops, and every call's §12.3 metadata; and
the second-read classifier, TorchXRayVision weights loaded after their hash check (decision
0019).

The models need the `models` extra in its own environment, apart from the `evaluators` extra;
its packages are imported only inside `load_engine`. Nothing here imports the evaluation module.
"""

from chestxpg.models.build import ModelBackends, NoClassifier, build_backends
from chestxpg.models.classifier import XrvClassifier, load_xrv
from chestxpg.models.config import (
    BackendsConfig,
    ClassifierConfig,
    ModelConfig,
    ModelFamily,
    TextRole,
)
from chestxpg.models.engine import Engine, Generation
from chestxpg.models.errors import BackendUnavailable, ModelConfigError, TemplateError
from chestxpg.models.images import ImageStore, hemithorax_box
from chestxpg.models.loaders import load_engine
from chestxpg.models.templates import (
    TEMPLATE_SET_NAMES,
    TemplateOptions,
    TemplateSet,
    load_template_set,
    named_template_set,
)
from chestxpg.models.text import ModelController, ModelGuidance, ModelTextLLM, RoleTextLLM
from chestxpg.models.vlm import ModelVLM

__all__ = [
    "TEMPLATE_SET_NAMES",
    "BackendUnavailable",
    "BackendsConfig",
    "ClassifierConfig",
    "Engine",
    "Generation",
    "ImageStore",
    "ModelBackends",
    "ModelConfig",
    "ModelConfigError",
    "ModelController",
    "ModelFamily",
    "ModelGuidance",
    "ModelTextLLM",
    "ModelVLM",
    "NoClassifier",
    "RoleTextLLM",
    "TemplateError",
    "TemplateOptions",
    "TemplateSet",
    "TextRole",
    "XrvClassifier",
    "build_backends",
    "hemithorax_box",
    "load_engine",
    "load_template_set",
    "load_xrv",
    "named_template_set",
]
