"""Model configuration (spec v0.7 §12.1, §12.4; decision 0016).

A model is pinned by a Hugging Face revision: a commit hash, never a branch or tag, since those
move. It loads from a local copy (`path`, recorded as made from that revision) or from the hub
at that revision, downloaded at run time. dtype, quantisation, the token cap and the device are
part of the pin, as is a vision family's image processor (`IMAGE_PROCESSORS`). Decoding is
not: it comes with each request (temperature 0 except PROBE, §9.2).

The VLM is Qwen2.5-VL (primary) or MedGemma (alternative). The text roles (guidance,
controller, verifier and final-check reviews) each name a model: the VLM's
language model in text mode (`vlm`) or one of `text_models`. One model may serve every role;
each role is recorded separately for the run manifest (§12.1, §12.3).
"""

import re
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from chestxpg.models.errors import ModelConfigError

REVISION_PATTERN = r"^[0-9a-f]{40}$"
DEVICE_PATTERN = r"^(auto|cpu|cuda(:[0-9]+)?)$"
VLM_ROLE_MODEL = "vlm"  # a role served by the VLM's language model in text mode
# Retired roles, each named in the error for a configuration that still has it: the writer
# (spec v0.7.3 W-1) and the final check, which makes no model call (researcher decision
# 2026-11-19).
RETIRED_WRITER_ROLE = "report_writer"
RETIRED_FINAL_CHECK_ROLE = "final_check"
RETIRED_ROLES = {
    RETIRED_WRITER_ROLE: "the report is rendered in code, with no model (spec v0.7.3 W-1)",
    RETIRED_FINAL_CHECK_ROLE: "FINAL_CHECK makes no model call: its checks are code",
}


class ModelFamily(StrEnum):
    QWEN2_5_VL = "qwen2.5-vl"  # e.g. Qwen/Qwen2.5-VL-7B-Instruct
    MEDGEMMA = "medgemma"  # e.g. google/medgemma-4b-it
    CAUSAL_LM = "causal-lm"  # a text-only chat model


VISION_FAMILIES = frozenset({ModelFamily.QWEN2_5_VL, ModelFamily.MEDGEMMA})

# The image processor each vision family loads (decision 0017 amendment 2026-11-13): the PIL
# class its checkpoints were saved with, never the torchvision ("fast") class that
# transformers now loads by default. Every run then prepares images on one code path, on the
# CPU, whatever the device and the torchvision version; it is the one the smoke tests ran.
IMAGE_PROCESSORS = {
    ModelFamily.QWEN2_5_VL: "Qwen2VLImageProcessor",
    ModelFamily.MEDGEMMA: "Gemma3ImageProcessor",
}


class TextRole(StrEnum):
    """The text-model roles (spec §2); the refiner comes with evolution (M7). No model
    writes the report: it is rendered in code (spec v0.7.3 W-1); nor checks it: FINAL_CHECK
    makes no model call (researcher decision 2026-11-19)."""

    GUIDANCE = "guidance"
    CONTROLLER = "controller"
    VERIFIER = "verifier"


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    family: ModelFamily
    model_id: str = Field(min_length=1)
    revision: str = Field(pattern=REVISION_PATTERN)
    path: Path | None = None  # a local copy made from `revision`; None: download it
    dtype: Literal["bfloat16", "float16", "float32"] = "bfloat16"
    quantisation: Literal["none"] = "none"
    max_new_tokens: int = Field(default=1024, ge=1)
    device: str = Field(default="auto", pattern=DEVICE_PATTERN)

    @field_validator("quantisation", mode="before")
    @classmethod
    def _quantisation(cls, value: Any) -> Any:
        if value != "none":
            raise ValueError(
                f"quantisation {value!r} needs bitsandbytes or similar, which is not approved "
                "(decision 0016); use 'none' with a dtype"
            )
        return value

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "ModelConfig":
        try:
            return cls.model_validate(dict(data))
        except ValidationError as error:
            raise ModelConfigError(_message(error)) from None

    @property
    def is_vision(self) -> bool:
        return self.family in VISION_FAMILIES

    @property
    def image_processor(self) -> str | None:
        """The image processor class the model loads; None for a text model."""
        return IMAGE_PROCESSORS.get(self.family)

    @property
    def precision(self) -> str:
        """What the call log records as quantisation: the quantisation and the dtype."""
        return f"{self.quantisation}/{self.dtype}"

    def describe(self) -> dict[str, Any]:
        """For the run manifest: everything but the local path."""
        return {
            "family": self.family.value,
            "model_id": self.model_id,
            "revision": self.revision,
            "source": "local" if self.path is not None else "huggingface",
            "dtype": self.dtype,
            "quantisation": self.quantisation,
            "max_new_tokens": self.max_new_tokens,
            "device": self.device,
        }


# The second-read classifier's library (decision 0019). Its DenseNet weights only: its ResNet
# weights load another way.
LIBRARY: Literal["torchxrayvision"] = "torchxrayvision"
DENSENET_PREFIX = "densenet121-"


class ClassifierConfig(BaseModel):
    """The pinned classifier. `weights_dir` is where the checked file lives; it is never
    written to the manifest or named in an error."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    library: Literal["torchxrayvision"] = LIBRARY
    weights: str = Field(min_length=1)  # the library's weights name
    weights_file: str = Field(pattern=r"^[^/\\]+$")  # the file name the library loads for it
    weights_dir: Path
    weights_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    device: str = Field(default="cpu", pattern=DEVICE_PATTERN)

    @field_validator("weights")
    @classmethod
    def _densenet(cls, value: str) -> str:
        if not value.startswith(DENSENET_PREFIX):
            raise ValueError(f"only the library's DenseNet weights ({DENSENET_PREFIX}*)")
        return value

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "ClassifierConfig":
        try:
            return cls.model_validate(dict(data))
        except ValidationError as error:
            raise ModelConfigError(_message(error)) from None

    def describe(self) -> dict[str, Any]:
        """For the run manifest: everything but the folder."""
        return {
            "library": self.library,
            "weights": self.weights,
            "weights_file": self.weights_file,
            "weights_sha256": self.weights_sha256,
            "device": self.device,
        }


class BackendsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    vlm: ModelConfig
    text_models: dict[str, ModelConfig] = Field(default_factory=dict)
    roles: dict[TextRole, str]
    # The second-read classifier; None: no classifier, so SECOND_READ adds no support.
    classifier: ClassifierConfig | None = None
    # Evolution's refiner (spec v0.8 §7.3, §20 #5; decision 0024): a model name as in `roles`
    # ("vlm" or a text model). Optional, so the arms' configurations and manifests are
    # unchanged; only evolution runs need it.
    refiner: str | None = None

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "BackendsConfig":
        roles = data.get("roles")
        for retired, why in RETIRED_ROLES.items():
            if isinstance(roles, Mapping) and retired in roles:
                raise ModelConfigError(f"roles: {retired} is not a role any more: {why}; remove it")
        try:
            config = cls.model_validate(dict(data))
        except ValidationError as error:
            raise ModelConfigError(_message(error)) from None
        if not config.vlm.is_vision:
            raise ModelConfigError(f"vlm: family {config.vlm.family.value!r} is not a vision model")
        if VLM_ROLE_MODEL in config.text_models:
            raise ModelConfigError(f"text_models: {VLM_ROLE_MODEL!r} names the VLM itself")
        missing = [role.value for role in TextRole if role not in config.roles]
        if missing:
            raise ModelConfigError(f"roles: no model for {missing}")
        known = {VLM_ROLE_MODEL, *config.text_models}
        unknown = sorted({name for name in config.roles.values() if name not in known})
        if unknown:
            raise ModelConfigError(f"roles: unknown models {unknown}")
        if config.refiner is not None and config.refiner not in known:
            raise ModelConfigError(f"refiner: unknown model {config.refiner!r}")
        return config

    @classmethod
    def from_file(cls, path: Path) -> "BackendsConfig":
        try:
            data = yaml.safe_load(path.read_bytes())
        except OSError:
            raise ModelConfigError("the model configuration cannot be read") from None
        except yaml.YAMLError:
            raise ModelConfigError("the model configuration is not YAML") from None
        if not isinstance(data, dict):
            raise ModelConfigError("the model configuration is not a mapping")
        return cls.from_mapping(data)

    def model_name(self, role: TextRole) -> str:
        return self.roles[role]

    def refiner_model(self) -> ModelConfig:
        """The refiner's model. Raises `ModelConfigError` when none is configured."""
        if self.refiner is None:
            raise ModelConfigError("refiner: no model is configured for the refiner")
        return self.vlm if self.refiner == VLM_ROLE_MODEL else self.text_models[self.refiner]

    def model_for(self, role: TextRole) -> ModelConfig:
        name = self.roles[role]
        return self.vlm if name == VLM_ROLE_MODEL else self.text_models[name]

    def manifest(self) -> dict[str, Any]:
        """The VLM and every text role, each with its model, for the run manifest."""
        out: dict[str, Any] = {VLM_ROLE_MODEL: self.vlm.describe()}
        for role in TextRole:
            out[role.value] = {"model": self.roles[role], **self.model_for(role).describe()}
        if self.refiner is not None:
            out["refiner"] = {"model": self.refiner, **self.refiner_model().describe()}
        return out


def _message(error: ValidationError) -> str:
    parts = []
    for problem in error.errors():
        where = ".".join(str(p) for p in problem["loc"]) or "config"
        text = re.sub(r"^Value error, ", "", problem["msg"])
        parts.append(f"{where}: {text}")
    return "; ".join(parts)
