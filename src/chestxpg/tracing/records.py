"""Log record models (spec §12.3; decision 0011). The per-round log belongs to evolution
(out of scope).

Every record carries `record_type` and `log_schema` (defaults, so the executor's existing
constructor calls are unchanged) and `logged_at`, stamped by the tracer from its clock.
"""

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.backends.types import DecodingParams
from chestxpg.enums import Arm, Outcome, Split
from chestxpg.graph.io import graph_sha256
from chestxpg.graph.models import Graph, NodeType
from chestxpg.state.models import FinalCheckResult, PathStep, Report, State
from chestxpg.vocab.errors import VocabularyError
from chestxpg.vocab.vocabulary import Vocabulary

LOG_SCHEMA: Literal[1] = 1
# A vocabulary built without file bytes has no hash (decision 0003); logs then say so.
UNHASHED_VOCABULARY = "<unhashed>"
# A manifest field the tracer could not learn (manifest derived from records, decision 0011).
UNKNOWN = "<unknown>"

# Manifest `config` key naming what produced the model outputs (decision 0011 amendment).
# A run on scripted backends is SIMULATED and its summary says so; its logs are never
# results.
BACKEND_KIND = "backend_kind"


class BackendKind(StrEnum):
    SCRIPTED = "scripted"  # chestxpg.backends.scripted: scripted outputs, no model
    MODEL = "model"


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CallRecord(_Record):
    """Per-call log."""

    record_type: Literal["call"] = "call"
    log_schema: Literal[1] = LOG_SCHEMA
    logged_at: str | None = None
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

    record_type: Literal["study"] = "study"
    log_schema: Literal[1] = LOG_SCHEMA
    logged_at: str | None = None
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

    record_type: Literal["decision"] = "decision"
    log_schema: Literal[1] = LOG_SCHEMA
    logged_at: str | None = None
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


class StepKind(StrEnum):
    STUDY_START = "study_start"
    NODE = "node"
    STUDY_END = "study_end"


class StepRecord(_Record):
    """Per-step log (decision 0013). Stub."""

    record_type: Literal["step"] = "step"


class RunManifest(_Record):
    """One per run directory (§12.3, §12.4). `code_version` is passed in by the caller: the
    tracer never runs git. `node_types` maps node IDs to types for per-node measures."""

    record_type: Literal["manifest"] = "manifest"
    log_schema: Literal[1] = LOG_SCHEMA
    run_id: str
    arm: Arm
    split: Split
    graph_id: str
    graph_sha256: str
    vocabulary_sha256: str
    node_types: dict[str, NodeType] = Field(default_factory=dict)
    config: dict[str, Any] = Field(default_factory=dict)
    code_version: str | None = None
    started_at: str | None = None  # set by the tracer
    ended_at: str | None = None  # set by the tracer on close

    @classmethod
    def for_run(
        cls,
        *,
        run_id: str,
        arm: Arm,
        split: Split,
        graph: Graph,
        vocabulary: Vocabulary,
        config: dict[str, Any] | None = None,
        code_version: str | None = None,
    ) -> "RunManifest":
        """The manifest of a run of `graph` with `vocabulary` (hashes computed here)."""
        try:
            vocabulary_hash = vocabulary.sha256
        except VocabularyError:
            vocabulary_hash = UNHASHED_VOCABULARY
        return cls(
            run_id=run_id,
            arm=arm,
            split=split,
            graph_id=graph.graph_id,
            graph_sha256=graph_sha256(graph),
            vocabulary_sha256=vocabulary_hash,
            node_types={node.id: node.type for node in graph.nodes},
            config=dict(config or {}),
            code_version=code_version,
        )
