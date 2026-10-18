"""Log record models (spec §12.3). The per-round log belongs to evolution (out of scope)."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.backends.types import DecodingParams
from chestxpg.enums import Arm, Outcome, Split
from chestxpg.state.models import FinalCheckResult, PathStep, Report, State


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CallRecord(_Record):
    """Per-call log."""

    run_id: str
    arm: Arm
    split: Split
    graph_id: str
    graph_hash: str
    vocabulary_hash: str
    study_hash: str
    node_id: str
    step: int = Field(ge=0)
    call_id: str
    template_id: str
    template_hash: str | None  # None while template text is unwritten
    input_hash: str
    model_id: str
    model_revision: str
    quantisation: str | None
    decoding_params: DecodingParams
    seed: int | None
    raw_output: str
    parsed_output: dict[str, Any] | None
    status: Outcome
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    latency_s: float = Field(ge=0)
    gpu_seconds: float | None = Field(ge=0)


class StudyTotals(_Record):
    calls: int = Field(ge=0)
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    latency_s: float = Field(ge=0)
    gpu_seconds: float | None = Field(ge=0)


class StudyRecord(_Record):
    """Per-study log."""

    run_id: str
    study_hash: str
    arm: Arm
    split: Split
    graph_id: str
    final_state: State
    path: list[PathStep]
    report_versions: list[Report]  # sentence -> entry links live in each Report
    final_check: FinalCheckResult | None
    totals: StudyTotals


class DecisionRecord(_Record):
    """Per-decision log."""

    run_id: str
    study_hash: str
    step: int = Field(ge=0)
    decision_node: str
    admissible: list[str]
    guidance_input_hash: str | None  # None when only "proceed" was admissible
    advice_text: str
    suggested_action: str | None
    chosen_action: str
    adherence: bool | None  # chosen == suggested; None when there is no suggestion
    discarded: bool  # advice discarded for asserting findings (spec §4.3)
