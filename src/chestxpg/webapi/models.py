"""Response models of the reviewer API (decision 0013). Built from the pipeline's own models
(graph, registry entry, validation result, diff, run records) wherever they exist, so the
OpenAPI schema and the frontend's generated types follow the pipeline's contract."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from chestxpg.enums import Arm, FailureCode, Outcome, Split
from chestxpg.graph.models import Budget, CyclePolicy, Graph, Placeholder
from chestxpg.graph.registry import GraphStatus, RegistryEntry
from chestxpg.state import State
from chestxpg.state.models import StudyNormal
from chestxpg.tracing import (
    BackendKind,
    CallRecord,
    DecisionRecord,
    LogProblem,
    MeasureSummary,
    RunManifest,
    StepRecord,
)
from chestxpg.validation import CheckId

API_VERSION = "v1"
API_PREFIX = f"/api/{API_VERSION}"
# W3: shown on every page of the frontend.
DISCLAIMER = (
    "Research use only — not a diagnostic device. This tool displays artefacts of a "
    "research pipeline; it is not for diagnosis or any clinical decision."
)
PLACEHOLDER_CAP = "placeholder_cap"
BOUNDS_NOTE = (
    "Worst-case calls and the reserve are bounds from the shared cost table (decisions "
    "0007, 0009), not realised calls."
)


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Meta(_Response):
    api_version: str
    app_version: str
    code_version: str
    vocabulary_version: str | None  # metadata.version of the vocabulary file
    vocabulary_sha256: str
    disclaimer: str


class GraphList(_Response):
    """The registry index (decision 0008), sorted by graph ID."""

    graphs: list[RegistryEntry]


class GraphHeader(_Response):
    graph_id: str
    parent_id: str | None
    sha256: str
    status: GraphStatus
    schema_version: str
    vocabulary_version: str
    vocabulary_sha256: str | None
    cycle_policy: CyclePolicy
    budget: Budget  # placeholders exactly as written, e.g. "<set from P0>"
    coverage_list: list[str]


class GraphDetail(_Response):
    header: GraphHeader
    graph: Graph


class CheckStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


class CheckIssue(_Response):
    message: str
    location: str | None  # "node:<id>", "edge:<source>-><target>", or None (graph)
    reason: str | None = None  # "placeholder_cap": B5 fails only for the unset cap


class CheckReport(_Response):
    check: CheckId
    status: CheckStatus
    failures: list[CheckIssue]
    skipped_reason: str | None = None


class ValidationReport(_Response):
    """`validate()` against the configured vocabulary and template manifest, every check
    in order, with B5's worst case and the executor's reserve at START."""

    graph_id: str
    ok: bool
    checks: list[CheckReport]
    call_cap: int | Placeholder
    worst_case_calls: int | None  # None: no walkable START->END topology
    reserve_at_start: int | None  # None: the executor would refuse the graph
    note: str


# ---------------------------------------------------------------------------
# runs, studies and steps (decisions 0011, 0013)
# ---------------------------------------------------------------------------


class RunListItem(_Response):
    """One run folder. Manifest fields are None when the run cannot be read (`error`). A
    smoke-test run (split SMOKE) has its manifest fields and an `error` saying it is not
    measured (decision 0016)."""

    run: str  # the folder name, the run's ID in every URL
    run_id: str | None = None
    arm: Arm | None = None
    split: Split | None = None
    graph_id: str | None = None
    graph_sha256: str | None = None
    vocabulary_sha256: str | None = None
    code_version: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    log_schema: int | None = None
    backend_kind: BackendKind | None = None
    simulated: bool = False  # backend_kind "scripted": show SIMULATED (W3)
    n_studies: int | None = None
    steps_available: bool = False
    problems: list[LogProblem] = []
    error: str | None = None


class RunList(_Response):
    runs: list[RunListItem]


class RunDetail(_Response):
    run: str
    manifest: RunManifest
    backend_kind: BackendKind | None
    simulated: bool
    steps_available: bool
    problems: list[LogProblem]
    summary: MeasureSummary  # computed on request, never written (vocabulary checked if same)


class StudyOverview(_Response):
    study_hash: str
    graph_id: str
    final_outcome: Outcome | None  # outcome of the last path step
    path_steps: int
    attempts: int | None  # from the step records; None without them
    failure_codes: list[FailureCode]
    regions_assessed: int
    regions_not_assessed: int
    study_normal: StudyNormal | None
    report_sentences: int
    calls: int


class StudyList(_Response):
    run: str
    studies: list[StudyOverview]


class StepView(_Response):
    """One step record with the calls and decisions it made, and the state after it.

    Step records are keyed by (attempt, kind, step): study_start, node and study_end records
    share step numbers, and a rerun repeats them. Calls join on (attempt, step) to the node
    record of their node; decisions on (attempt, step, DECIDE node). Decisions from logs
    written before they carried `attempt` join in log order (both files are
    chronological)."""

    record: StepRecord
    calls: list[CallRecord]
    decisions: list[DecisionRecord]
    state_after: State | None  # replayed; None after a replay error


class StudySteps(_Response):
    run: str
    study_hash: str
    available: bool
    note: str | None = None
    final_attempt: int | None = None
    replay_matches_final: bool | None = None  # replay_study == the study record's final state
    replay_error: str | None = None
    steps: list[StepView] = []
    unjoined_calls: list[CallRecord] = []
    unjoined_decisions: list[DecisionRecord] = []
