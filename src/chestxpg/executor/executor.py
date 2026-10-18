"""Executor interface (spec §4.2-4.3, §5.2)."""

from dataclasses import dataclass
from typing import Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from chestxpg.backends.protocols import VLM, Classifier, Controller, GuidanceLLM, TextLLM
from chestxpg.enums import Arm, Outcome, Split
from chestxpg.graph.models import Graph
from chestxpg.state.models import State
from chestxpg.tracing.writers import Tracer
from chestxpg.vocab.vocabulary import Vocabulary


class NodeRunner(Protocol):
    """Node contract (spec §4.2): reads only its declared inputs, writes only its declared
    fields and logs every model call."""

    def run(self, state: State) -> tuple[State, Outcome]: ...


class StudyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    study_id: str  # hashed
    split: Split
    arm: Arm
    run: int | None = Field(default=None, ge=1)  # evolution run r; set iff arm is F
    image_ref: str  # file hash

    @model_validator(mode="after")
    def _check_run(self) -> Self:
        if (self.arm is Arm.F) != (self.run is not None):
            raise ValueError("run is required for, and only for, arm F")
        return self


@dataclass(frozen=True)
class Backends:
    vlm: VLM
    guidance: GuidanceLLM
    controller: Controller
    classifier: Classifier
    text_llm: TextLLM


def execute(
    graph: Graph,
    study: StudyInput,
    *,
    vocabulary: Vocabulary,
    backends: Backends,
    tracer: Tracer,
) -> State:
    """Run one study through `graph`.

    Returns the final State, which holds the report. The §4.3 pseudo-code returns only the
    report; the per-study log (§12.3) needs the final state.
    """
    raise NotImplementedError
