"""The generation engine the backends drive (decisions 0016, 0017): one loaded model that turns
a prompt (a user part, and a system part when the template has one) and images into text. The
real engine (`_hf`) runs transformers; tests use a fake. The backends own templates, parsing
and call metadata; the engine owns the model, its image processor and the timing.

A vision model's image processor is the one its family pins (`IMAGE_PROCESSORS`); the
engine refuses any other and records the class and its settings for the run manifest
(decision 0017 amendment 2026-11-13).
"""

from collections.abc import Mapping, Sequence
from enum import Enum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.models.config import ModelConfig
from chestxpg.models.errors import BackendUnavailable

# what a processor's settings repeat of its own identity
_IDENTITY_KEYS = frozenset({"_processor_class", "image_processor_type"})


class Generation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str  # the new tokens only, decoded without special tokens
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    latency_s: float = Field(ge=0)
    gpu_seconds: float | None = Field(default=None, ge=0)  # None off the GPU


class Engine(Protocol):
    @property
    def model(self) -> ModelConfig: ...

    @property
    def implementation(self) -> str:
        """What runs the model, with versions, for the run manifest."""
        ...

    @property
    def device(self) -> str: ...

    @property
    def image_processor(self) -> dict[str, Any] | None:
        """The image processor that prepares the images, `{"class", "settings"}`, for the run
        manifest; None for a text model."""
        ...

    @property
    def environment(self) -> dict[str, Any]:
        """The machine and the software the model runs on, for the run manifest
        (`models.environment.runtime_environment`; decision 0018)."""
        ...

    @property
    def device_map(self) -> dict[str, str]:
        """Where each part of the model was placed, device as torch names it (decision
        0018)."""
        ...

    def generate(
        self,
        prompt: str,
        images: Sequence[Any],
        *,
        system: str | None = None,
        max_new_tokens: int,
        temperature: float,
        seed: int | None,
    ) -> Generation:
        """Greedy at temperature 0; sampling with `seed` otherwise."""
        ...

    def peak_gpu_memory_bytes(self) -> int | None: ...


def image_processor_record(model: ModelConfig, processor: Any) -> dict[str, Any]:
    """`processor`'s class and settings (its `to_dict()`, as JSON, keys sorted). Raises
    `BackendUnavailable` unless it is the class `model`'s family pins: another class, such
    as the "fast" one a newer transformers loads by default, prepares images differently."""
    expected = model.image_processor
    if expected is None:
        raise BackendUnavailable(f"{model.model_id}: a text model takes no image processor")
    loaded = type(processor).__name__
    if loaded != expected:
        raise BackendUnavailable(
            f"{model.model_id}: transformers loaded the image processor {loaded}, not the "
            f"pinned {expected}; check the installed transformers against uv.lock"
        )
    settings: Mapping[str, Any] = processor.to_dict()
    return {
        "class": loaded,
        "settings": {
            key: _plain(settings[key]) for key in sorted(settings) if key not in _IDENTITY_KEYS
        },
    }


def _plain(value: Any) -> Any:
    """`value` as JSON gives it back: an enum as its value, a tuple as a list."""
    if isinstance(value, Enum):
        return _plain(value.value)
    if isinstance(value, Mapping):
        return {str(k): _plain(value[k]) for k in sorted(value)}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)
