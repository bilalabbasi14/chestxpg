"""The generation engine the backends drive (decisions 0016, 0017): one loaded model that turns
a prompt (a user part, and a system part when the template has one) and images into text. The
real engine (`_hf`) runs transformers; tests use a fake. The backends own templates, parsing
and call metadata; the engine owns the model and the timing.
"""

from collections.abc import Sequence
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.models.config import ModelConfig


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
