"""State and evidence-record models (spec §4.1, §4.5).

Concept IDs, region names and severities are plain strings here; their allowed values come
from the vocabulary and are checked at runtime. The models enforce only rules that need no
vocabulary: R2 (`OTHER` is never `absent`) and `other_text` belonging to `OTHER` alone.
"""

from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from chestxpg.enums import (
    Arm,
    Assertion,
    FailureCode,
    Outcome,
    RegionStatus,
    Side,
    Split,
    Zone,
)

# Controlled free-text escape concept (spec §4.1 "concept: <active concept ID> | OTHER").
# Schema constant, not vocabulary content; an integrity test checks it against the vocab.
OTHER_CONCEPT_ID = "OTHER"


class _StateModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class SupportSource(StrEnum):
    VLM_FULL = "vlm_full"
    VLM_CROP = "vlm_crop"
    CLASSIFIER = "classifier"
    PROBE = "probe"


class ConflictStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"
    DOWNGRADED = "downgraded"


class SentenceKind(StrEnum):
    FINDING = "finding"
    NEGATIVE = "negative"
    LIMITATION = "limitation"


class ReportSource(StrEnum):
    """Who rendered a report: GENERATE_REPORT, or the executor's forced template at budget
    exhaustion (§5.2). Both render it in code, the same way (spec v0.7.3 W-1); the value
    `writer` names the node, which no longer calls a model."""

    WRITER = "writer"
    TEMPLATE = "template"


class StudyNormal(StrEnum):
    """Derived replacement for "No Finding" (spec §4.5 hard rule 4, D5)."""

    TRUE = "true"
    FALSE = "false"
    UNDETERMINED = "undetermined"


class _Record(BaseModel):
    # Immutable: with validate_assignment, pydantic keeps an invalid value after a failed
    # model-level check, so a mutable entry could end up violating R2. A changed entry is a
    # new entry: EvidenceEntry.replace() (model_copy(update=...) skips validation).
    model_config = ConfigDict(extra="forbid", frozen=True)


class Support(_Record):
    """An independent read of an entry's concept (zoom, probe, classifier; decision 0010).
    `agrees`: same polarity as the entry; None = neutral, recorded but counted neither as
    agreement nor as disagreement (classifier support on an `indeterminate` entry, spec v0.7
    §5.4, V7-12). `assertion`/`side`: what the read said, for the verifier's V1/V3 rules;
    `call_id`: the call that produced it."""

    source: SupportSource
    agrees: bool | None
    assertion: Assertion | None = None
    side: Side | None = None
    call_id: str | None = None


class EvidenceEntry(_Record):
    entry_id: str
    concept: str
    other_text: str | None = None  # token limit is a runtime check against the vocabulary
    assertion: Assertion
    side: Side
    zone: Zone
    severity: str
    region: str
    source_node: str
    input: str
    # Provenance: exactly one of the model call that produced the entry, or the source
    # entries it was derived from (e.g. an R6 bilateral merge, which stays traceable).
    call_id: str | None = None
    derived_from: list[str] = Field(default_factory=list)
    support: list[Support] = Field(default_factory=list)

    def replace(self, **changes: Any) -> Self:
        """Return a changed copy, rebuilt through the constructor so every rule (incl. R2)
        is checked again. Use this, never model_copy(update=...)."""
        return type(self).model_validate({**dict(self), **changes})

    @model_validator(mode="after")
    def _check_provenance(self) -> Self:
        if (self.call_id is None) == (not self.derived_from):
            raise ValueError("entry needs exactly one of call_id or non-empty derived_from")
        return self

    @model_validator(mode="after")
    def _check_other(self) -> Self:
        is_other = self.concept == OTHER_CONCEPT_ID
        if is_other and self.assertion is Assertion.ABSENT:
            raise ValueError("R2_other_never_absent: OTHER entries may not be 'absent'")
        if is_other and self.other_text is None:
            raise ValueError("OTHER entries require other_text")
        if not is_other and self.other_text is not None:
            raise ValueError("other_text is only allowed when concept is OTHER")
        return self


# A RegionState field removed by V7-16 that run logs of schemas 1 and 2 still hold.
LEGACY_CALL_COUNT = "n_calls"


class RegionState(_StateModel):
    """Per-node call counts come from the call log (`node_id`), not from the state (spec
    v0.7 §4.1; V7-16)."""

    status: RegionStatus
    queried_concepts: list[str] = Field(default_factory=list)
    not_assessed_concepts: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _drop_logged_call_count(cls, data: Any) -> Any:
        """Region snapshots in run logs of schemas 1 and 2 carry `n_calls`, a counter that
        was never incremented (V7-16); it is dropped so those logs stay readable."""
        if isinstance(data, dict) and LEGACY_CALL_COUNT in data:
            return {k: v for k, v in data.items() if k != LEGACY_CALL_COUNT}
        return data


# Conflict types that only flag and never change an entry (decision 0010): the verifier's
# advisory LLM review, and the writer's note that an unsided entry was written in its own
# sentence. Reported apart from the conflicts the verifier handles, so evolution's conflict
# statistics (§7.2) are not inflated (decision 0011).
LLM_FLAG = "llm_flag"
UNSIDED_WRITTEN_SEPARATELY = "unsided_written_separately"
ADVISORY_CONFLICT_TYPES = frozenset({LLM_FLAG, UNSIDED_WRITTEN_SEPARATELY})
# A conflict the verifier resolves (decision 0010): sided and unsided entries of one concept
# disagree on certainty. Reported as its own process measure (decision 0011).
CERTAINTY_MISMATCH = "certainty_mismatch"


class Conflict(_StateModel):
    entry_ids: list[str] = Field(min_length=1)
    # DRAFT(spec§5.4): conflict type is a free string; §5.4 describes assertion, side and
    # classifier-VLM conflicts but fixes no identifiers.
    type: str
    status: ConflictStatus


class Quality(_StateModel):
    # DRAFT(spec§3.2): the four fields are free strings; quality_v1's value lists are a
    # draft (decision 0017, T1), and a value off the list is stored as given. `flags`: the
    # reply's affected regions within the coverage.
    projection: str | None = None
    rotation: str | None = None
    inspiration: str | None = None
    penetration: str | None = None
    flags: list[str] = Field(default_factory=list)


class BudgetUsage(_StateModel):
    calls_used: int = Field(default=0, ge=0)
    calls_reserved: int = Field(default=0, ge=0)
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)


class PathStep(_StateModel):
    step: int = Field(ge=0)
    node_id: str
    action: str | None = None
    call_id: str | None = None
    outcome: Outcome


class ForcedTemplateCause(StrEnum):
    # Why the executor wrote the code template (decisions 0010, 0011): the budget ran out
    # before GENERATE_REPORT (§5.2), zero by construction on a valid graph. The writer's and
    # the final check's causes are gone with the writer model (spec v0.7.3 §2.6); older
    # logs that carry them are counted as unknown.
    BUDGET = "budget"


# Failure codes renamed since a log could have been written (spec v0.7.3 §2.6): read as the
# current code, so that older logs still load.
RENAMED_FAILURE_CODES = {"template_check_failed": FailureCode.FINAL_CHECK_FAILED}


class FailureRecord(_Record):
    """One §5.2 failure, "logged as" `code` (decision 0007). `node_id` is None for a
    study-level failure (e.g. `system_fail` after the rerun). `cause` is set for
    `forced_template` (a `ForcedTemplateCause` value, decision 0011) and None otherwise.
    `targets` is set for `budget_floor`: the optional nodes refused at the reserve, i.e. a
    refused trigger's target, or every option refused at one DECIDE visit (B2.17)."""

    step: int = Field(ge=0)
    node_id: str | None
    code: FailureCode
    detail: str = ""
    cause: str | None = None
    targets: list[str] = Field(default_factory=list)  # empty in logs written before it

    @field_validator("code", mode="before")
    @classmethod
    def _renamed(cls, value: Any) -> Any:
        return RENAMED_FAILURE_CODES.get(value, value) if isinstance(value, str) else value


class Derived(_StateModel):
    study_normal: StudyNormal | None = None  # None until computed


class ReportSentence(_StateModel):
    text: str
    entry_ids: list[str] = Field(default_factory=list)
    kind: SentenceKind
    region: str | None = None  # the not_assessed region a limitation sentence traces to

    # mode="before" also runs on assignment, before the new value is stored.
    @model_validator(mode="before")
    @classmethod
    def _check_region(cls, data: Any) -> Any:
        if isinstance(data, dict):
            is_limitation = data.get("kind") == SentenceKind.LIMITATION
            if is_limitation != (data.get("region") is not None):
                raise ValueError("region is required for, and only for, limitation sentences")
        return data


class FinalCheckResult(_StateModel):
    """Per-check pass/fail; None = check not run (the final check has not run yet)."""

    coverage: bool | None = None
    traceability: bool | None = None
    contradiction: bool | None = None
    laterality: bool | None = None
    negative_provenance: bool | None = None


class Report(_StateModel):
    text: str
    version: int = Field(ge=1)
    sentences: list[ReportSentence] = Field(default_factory=list)
    final_check: FinalCheckResult = Field(default_factory=FinalCheckResult)
    # logs written before the field existed read as `writer`
    source: ReportSource = ReportSource.WRITER


class State(_StateModel):
    study_id: str  # hashed
    split: Split
    arm: Arm
    run: int | None = Field(default=None, ge=1)  # evolution run r; set iff arm is F
    graph_id: str
    vocabulary_version: str
    image_ref: str | None = None  # file hash
    crops: dict[str, str] = Field(default_factory=dict)  # crop name -> file hash
    quality: Quality = Field(default_factory=Quality)
    regions: dict[str, RegionState] = Field(default_factory=dict)
    evidence: list[EvidenceEntry] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    budget: BudgetUsage = Field(default_factory=BudgetUsage)
    path: list[PathStep] = Field(default_factory=list)
    derived: Derived = Field(default_factory=Derived)
    report: Report | None = None
    failures: list[FailureRecord] = Field(default_factory=list)  # §5.2, decision 0007
    # every report version, oldest first; `report` is the last (§12.3, decision 0010)
    report_versions: list[Report] = Field(default_factory=list)

    # mode="before" also runs on assignment, before the new value is stored.
    @model_validator(mode="before")
    @classmethod
    def _check_run(cls, data: Any) -> Any:
        if isinstance(data, dict) and (data.get("arm") == Arm.F) != (data.get("run") is not None):
            raise ValueError("run is required for, and only for, arm F")
        return data
