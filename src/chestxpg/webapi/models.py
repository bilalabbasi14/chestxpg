"""Response models of the reviewer API (decision 0013). Built from the pipeline's own models
(graph, registry entry, validation result, diff, run records) wherever they exist, so the
OpenAPI schema and the frontend's generated types follow the pipeline's contract."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from chestxpg.graph.models import Budget, CyclePolicy, Graph, Placeholder
from chestxpg.graph.registry import GraphStatus, RegistryEntry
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
