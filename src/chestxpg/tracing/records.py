"""Log record models (spec §12.3; decision 0011). The per-round log belongs to evolution
(out of scope).

Every record carries `record_type` and `log_schema` (defaults, so the executor's existing
constructor calls are unchanged) and `logged_at`, stamped by the tracer from its clock.

Log schema 2 (decision 0013) adds per-step records (`StepRecord`, `steps.jsonl`),
`CallRecord.attempt` and `DecisionRecord.attempt`; schema 1 logs, and schema 2 logs written
before decision records carried the attempt, still load.
"""

from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from chestxpg.backends.types import DecodingParams
from chestxpg.enums import Arm, Outcome, Split
from chestxpg.graph.io import graph_sha256
from chestxpg.graph.models import Graph, NodeType
from chestxpg.state.models import FinalCheckResult, PathStep, Report, State
from chestxpg.tracing.deltas import StateDelta
from chestxpg.vocab.errors import VocabularyError
from chestxpg.vocab.vocabulary import Vocabulary

LOG_SCHEMA: Literal[2] = 2
# Schemas `load_run` reads; step records exist from schema 2 on.
SUPPORTED_LOG_SCHEMAS = frozenset({1, 2})
LogSchema = Literal[1, 2]
# A vocabulary built without file bytes has no hash (decision 0003); logs then say so.
UNHASHED_VOCABULARY = "<unhashed>"
# A manifest field the tracer could not learn (manifest derived from records, decision 0011).
UNKNOWN = "<unknown>"

# Manifest `config` key marking a smoke test of the real models (decision 0016): true exactly
# when the split is SMOKE.
SMOKE_TEST = "smoke_test"


def check_smoke_split(split: Split, config: dict[str, Any]) -> None:
    """A run is on the SMOKE split if and only if its manifest is marked `smoke_test: true`:
    a smoke test can neither use a data split nor be mistaken for one. Raises `ValueError`."""
    marked = config.get(SMOKE_TEST) is True
    if split is Split.SMOKE and not marked:
        raise ValueError(f"the SMOKE split needs `{SMOKE_TEST}: true` in the manifest config")
    if marked and split is not Split.SMOKE:
        raise ValueError(f"a manifest marked `{SMOKE_TEST}: true` must use the SMOKE split")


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
    log_schema: LogSchema = LOG_SCHEMA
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
    attempt: int | None = Field(default=None, ge=1)  # §5.2 rerun; None in schema 1 logs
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
    latency_s: float = Field(ge=0)  # the sum of call latencies, not elapsed time
    gpu_seconds: float | None = Field(ge=0)
    # elapsed time from the study's start to its end, every attempt included (§6 step 7);
    # None in logs written before the field existed
    wall_clock_s: float | None = Field(default=None, ge=0)


class StudyRecord(_Record):
    """Per-study log."""

    record_type: Literal["study"] = "study"
    log_schema: LogSchema = LOG_SCHEMA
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
    log_schema: LogSchema = LOG_SCHEMA
    logged_at: str | None = None
    run_id: str
    study_hash: str
    step: int = Field(ge=0)
    attempt: int | None = Field(default=None, ge=1)  # §5.2 rerun; None in older logs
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
    """Per-step log (decision 0013), joined to calls and decisions by study, attempt and
    step.

    - `study_start` opens every attempt and carries the full `initial_state`.
    - `node` is one executed step: every change from the start of that node to the start of
      the next node or the end of the attempt, including the executor's bookkeeping for it
      (a region marked not_assessed after a failed read, a refused triggered check, the
      forced template, `study_normal`). A failure's own `step` says where it is logged.
    - `study_end`, once per study after its last attempt: the changes made outside any
      step (the recovered-rerun `system_fail`, the empty report after two failed attempts,
      §5.2, and what a node changed before it failed).

    `calls_used` is the study's calls so far in this attempt. `budget_remaining` is exactly
    `max_calls - calls_used`; the reserve for guaranteed steps is `delta.budget.calls_reserved`.
    """

    record_type: Literal["step"] = "step"
    log_schema: Literal[2] = LOG_SCHEMA
    logged_at: str | None = None
    run_id: str
    study_hash: str
    attempt: int = Field(ge=1)
    kind: StepKind
    step: int = Field(ge=0)  # the path step; study_start 0, study_end the path length
    node_id: str | None
    outcome: Outcome | None
    calls_used: int = Field(ge=0)
    budget_remaining: int
    delta: StateDelta
    initial_state: State | None = None

    @model_validator(mode="after")
    def _check_kind(self) -> Self:
        path_step = self.delta.path_step
        if self.kind is StepKind.NODE:
            if path_step is None or (self.step, self.node_id, self.outcome) != (
                path_step.step,
                path_step.node_id,
                path_step.outcome,
            ):
                raise ValueError("a node step carries its path step (step, node, outcome)")
        elif path_step is not None or self.node_id is not None or self.outcome is not None:
            raise ValueError(f"a {self.kind.value} record has no node or path step")
        if (self.kind is StepKind.STUDY_START) != (self.initial_state is not None):
            raise ValueError("study_start records, and only they, carry the initial state")
        return self


class RunManifest(_Record):
    """One per run directory (§12.3, §12.4). `code_version` is passed in by the caller: the
    tracer never runs git. `node_types` maps node IDs to types for per-node measures.
    `report_region_order` is the reports' fixed section order, the vocabulary's coverage
    list (spec v0.7.3 §2.1); empty in manifests written before it."""

    record_type: Literal["manifest"] = "manifest"
    log_schema: LogSchema = LOG_SCHEMA
    run_id: str
    arm: Arm
    split: Split
    graph_id: str
    graph_sha256: str
    vocabulary_sha256: str
    node_types: dict[str, NodeType] = Field(default_factory=dict)
    report_region_order: list[str] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)
    code_version: str | None = None
    started_at: str | None = None  # set by the tracer
    ended_at: str | None = None  # set by the tracer on close

    @model_validator(mode="after")
    def _check_smoke(self) -> "RunManifest":
        check_smoke_split(self.split, self.config)
        return self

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
            # the order the report renderer uses (executor.runners report_region_order)
            report_region_order=vocabulary.region_ids(),
            config=dict(config or {}),
            code_version=code_version,
        )
