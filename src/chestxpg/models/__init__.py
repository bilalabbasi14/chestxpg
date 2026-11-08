"""Real model backends (spec v0.7 §2, §9.1, §9.2, §12.1, §12.3; decision 0016): the VLM
(Qwen2.5-VL or MedGemma) and the text models behind the existing backend protocols, with
pinned configurations, template sets, images and crops, and every call's §12.3 metadata.

The models need the `models` extra in its own environment, apart from the `evaluators` extra;
its packages are imported only inside `load_engine`. Nothing here imports the evaluation module.
"""

from chestxpg.models.build import ModelBackends, NoClassifier, build_backends
from chestxpg.models.config import (
    BackendsConfig,
    ModelConfig,
    ModelFamily,
    TextRole,
)
from chestxpg.models.engine import Engine, Generation
from chestxpg.models.errors import BackendUnavailable, ModelConfigError, TemplateError
from chestxpg.models.images import ImageStore, hemithorax_box
from chestxpg.models.loaders import load_engine
from chestxpg.models.templates import TemplateSet, load_template_set
from chestxpg.models.text import ModelController, ModelGuidance, ModelTextLLM, RoleTextLLM
from chestxpg.models.vlm import ModelVLM

__all__ = [
    "BackendUnavailable",
    "BackendsConfig",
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
    "TemplateSet",
    "TextRole",
    "build_backends",
    "hemithorax_box",
    "load_engine",
    "load_template_set",
]
