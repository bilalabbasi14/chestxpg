"""Procedural-graph models, schema 1.1 (spec §3.1-3.2).

The models fix the shape of a graph only. Whether a graph is admissible (invariants I1-I4,
structural checks B1-B9) is decided by `chestxpg.validation`, not here. Region names,
concept IDs, template IDs, relations and variants are plain strings checked there.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# An unresolved spec value such as "<set from P0>"; kept verbatim so B5 can reject it.
Placeholder = Annotated[str, StringConstraints(pattern=r"^<.+>$")]
CallCount = Annotated[int, Field(strict=True, ge=0)]
Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class _GraphModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NodeType(StrEnum):
    """Node library (spec §3.2)."""

    START = "START"
    END = "END"
    QUALITY_CHECK = "QUALITY_CHECK"
    ASSESS_REGION = "ASSESS_REGION"
    DECIDE = "DECIDE"
    ZOOM = "ZOOM"
    SECOND_READ = "SECOND_READ"
    PROBE = "PROBE"
    RECORD = "RECORD"
    VERIFY_EVIDENCE = "VERIFY_EVIDENCE"
    GENERATE_REPORT = "GENERATE_REPORT"
    FINAL_CHECK = "FINAL_CHECK"


class CyclePolicy(_GraphModel):
    allow_cycles: bool
    max_revisits_per_node: int = Field(ge=0)


class Budget(_GraphModel):
    # DRAFT(spec§3.1): the call cap is "set from P0" and the reserve is "computed"; until
    # then both accept a "<...>" placeholder, which B5 must reject.
    max_calls: CallCount | Placeholder
    reserved_for_guaranteed: CallCount | Placeholder


class _NodeBase(_GraphModel):
    id: str


class StartNode(_NodeBase):
    type: Literal[NodeType.START]


class EndNode(_NodeBase):
    type: Literal[NodeType.END]


class QualityCheckNode(_NodeBase):
    # DRAFT(spec§3.2): the spec gives no QUALITY_CHECK fields; its template and output
    # schema (quality_v1) are assumed fixed by the node type.
    type: Literal[NodeType.QUALITY_CHECK]


class AssessRegionNode(_NodeBase):
    type: Literal[NodeType.ASSESS_REGION]
    covers: list[str] = Field(min_length=1)
    operation: str
    input: str
    prompt_template: str
    output_schema: str
    max_calls: int = Field(ge=1)


class DecideNode(_NodeBase):
    type: Literal[NodeType.DECIDE]


class ZoomNode(_NodeBase):
    type: Literal[NodeType.ZOOM]
    # DRAFT(spec§7.3 E6): parameter names `crop` and `concept` assumed; the spec lists
    # the parameters (crop name, target concept) but not their field names.
    crop: str
    concept: str


class SecondReadNode(_NodeBase):
    type: Literal[NodeType.SECOND_READ]
    # The concepts this read targets (decision 0019): classifier support attaches only to
    # their entries. Empty by default so that older files load; the validator (B9) refuses a
    # SECOND_READ without targets.
    concepts: list[str] = Field(default_factory=list)


class ProbeNode(_NodeBase):
    type: Literal[NodeType.PROBE]
    # DRAFT(spec§7.3 E6): parameter names `concept` and `k` assumed; k in {3, 5} is
    # checked by the validator, not here.
    concept: str
    k: int = Field(ge=1)


class RecordNode(_NodeBase):
    type: Literal[NodeType.RECORD]


class VerifyEvidenceNode(_NodeBase):
    type: Literal[NodeType.VERIFY_EVIDENCE]
    # DRAFT(spec§20#22): variant is a free string; the whitelist (V1-V3, §5.4) belongs to
    # the validator.
    variant: str


class GenerateReportNode(_NodeBase):
    """No input field: the report is rendered from the evidence record only (I3), in code
    (spec v0.7.3 W-1)."""

    type: Literal[NodeType.GENERATE_REPORT]


class FinalCheckNode(_NodeBase):
    type: Literal[NodeType.FINAL_CHECK]
    # DRAFT(spec§20#22): variant is a free string; the whitelist (F1, §5.5) belongs to
    # the validator.
    variant: str


Node = Annotated[
    StartNode
    | EndNode
    | QualityCheckNode
    | AssessRegionNode
    | DecideNode
    | ZoomNode
    | SecondReadNode
    | ProbeNode
    | RecordNode
    | VerifyEvidenceNode
    | GenerateReportNode
    | FinalCheckNode,
    Field(discriminator="type"),
]


class Edge(_GraphModel):
    source: str
    target: str
    # DRAFT(spec§3.4 B1): relation is a free string; the spec names only TRIGGERS and the
    # fixed relation vocabulary is checked by the validator.
    relation: str
    condition: str | None = None  # None = unconditional
    guidance: str | None = None
    pitfalls: str | None = None


class Graph(_GraphModel):
    graph_id: str
    parent_id: str | None
    schema_version: Literal["1.1"]
    vocabulary_version: str
    # DRAFT(spec§3.4 B9): SHA-256 of the frozen vocabulary file, which B9 compares; §3.1 has
    # only the free-text vocabulary_version. Optional so §3.1-style files still parse;
    # GraphRegistry.freeze() requires it (decision 0008).
    vocabulary_sha256: Sha256Hex | None = None
    cycle_policy: CyclePolicy
    coverage_list: list[str]
    budget: Budget
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]
