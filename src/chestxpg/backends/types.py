"""Request and response types for model backends (spec §2, §4.3, §5.1, §12.3).

Requests carry template IDs and structured inputs only, never prompt text: templates are
written on PILOT data later (spec §3.2, §9.4) and resolved by the backend from their ID.
What each role may see follows spec §2 and §5.1; in particular no text-LLM request has an
image field (I3).
"""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.enums import Assertion, RegionStatus, Side
from chestxpg.state.models import EvidenceEntry, PathStep, Report, ReportSentence


class _BackendModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DecodingParams(_BackendModel):
    temperature: float = Field(ge=0)
    max_new_tokens: int | None = Field(default=None, ge=1)
    seed: int | None = None


class CallMeta(_BackendModel):
    """Per-call facts only the backend knows (spec §12.3 per-call log)."""

    model_id: str
    model_revision: str
    quantisation: str | None = None
    decoding: DecodingParams
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    latency_s: float = Field(ge=0)
    gpu_seconds: float | None = Field(default=None, ge=0)
    # SHA-256 of the template text the backend rendered; None while templates are unwritten
    # or the backend renders none (scripted backends). Decision 0016.
    template_hash: str | None = None


# --- VLM (perception) ---------------------------------------------------------------


class VLMRequest(_BackendModel):
    """One region, zoom, probe or quality question on the full image or a fixed crop."""

    call_id: str
    template_id: str
    image_ref: str
    crop: str | None = None  # None = full image
    finding_concepts: list[str] = Field(default_factory=list)  # structured findings list
    yes_no_concepts: list[str] = Field(default_factory=list)  # explicit yes/no questions
    output_schema_id: str
    output_schema: dict[str, Any]  # JSON schema generated from the vocabulary
    quality_flags: list[str] = Field(default_factory=list)
    decoding: DecodingParams


class VLMResponse(_BackendModel):
    raw_output: str
    parsed: dict[str, Any] | None  # None = unparsable or refused; executor decides (§5.2)
    meta: CallMeta


class VLMFreeTextRequest(_BackendModel):
    """Arm A (spec §9.1): findings from the full image in one call, as free text. No output
    schema, no crop, no question set and no quality flags: the single pass sees the image and
    the template only (decision 0016)."""

    call_id: str
    template_id: str
    image_ref: str
    decoding: DecodingParams


class VLMFreeTextResponse(_BackendModel):
    raw_output: str  # the findings text as the model wrote it; nothing is parsed
    meta: CallMeta


# --- Guidance LLM (Psi) and controller ---------------------------------------------


class EntrySummary(_BackendModel):
    concept: str
    assertion: Assertion
    side: Side


class StateSummary(_BackendModel):
    """State summary passed to the guidance LLM and controller (spec §5.1)."""

    regions: dict[str, RegionStatus]
    entries: list[EntrySummary] = Field(default_factory=list)
    open_conflicts: int = Field(default=0, ge=0)


class GuidanceContext(_BackendModel):
    """Arms D/F pass the hop-grouped subgraph text; arm B passes tool descriptions.
    `current_node`: the DECIDE node advised, which the path holds only after it decides
    (decision 0017)."""

    call_id: str
    template_id: str
    current_node: str
    state_summary: StateSummary
    recent_steps: list[PathStep] = Field(default_factory=list)
    subgraph_hops: list[list[str]] | None = None  # edge text per hop, no relation labels
    tool_descriptions: list[str] | None = None
    decoding: DecodingParams


class GuidanceResponse(_BackendModel):
    advice_text: str  # free text ending in "Suggested action: <id|none>"; parsed by executor
    meta: CallMeta


class ControllerContext(_BackendModel):
    """Everything the controller sees except the admissible set, passed separately (§4.3)."""

    call_id: str
    template_id: str
    state_summary: StateSummary
    advice: str
    calls_remaining: int = Field(ge=0)
    decoding: DecodingParams


class ControllerResponse(_BackendModel):
    action: str  # may be inadmissible; the executor treats that as "proceed" (§5.2)
    reason: str
    meta: CallMeta
    # The model's reply as written, logged untruncated (§12.3); None for a backend whose
    # reply is the action itself (scripted). Decision 0016.
    raw_output: str | None = None


# --- Second-read classifier ---------------------------------------------------------


class ClassifierRequest(_BackendModel):
    call_id: str
    image_ref: str


class ClassifierResponse(_BackendModel):
    # Classifier label -> probability. Labels are the classifier's own; the label -> concept
    # table is spec §20 #39, applied outside the backend.
    probabilities: dict[str, float]
    meta: CallMeta


# --- Text LLM (report writer, verifier, final check) -------------------------------


class TextLLMRole(StrEnum):
    REPORT_WRITER = "report_writer"
    VERIFIER = "verifier"
    FINAL_CHECK = "final_check"


class TextLLMRequest(_BackendModel):
    """Evidence-only input: there is no image field (I3, spec §5.1). The writer also gets
    the planned sentences, whose order and grouping it chooses (decision 0017, T2); each role
    gets the JSON schema of its reply, generated next to the reply's parser."""

    call_id: str
    role: TextLLMRole
    template_id: str
    evidence: list[EvidenceEntry] = Field(default_factory=list)
    not_assessed_regions: list[str] = Field(default_factory=list)
    quality_flags: list[str] = Field(default_factory=list)
    report: Report | None = None  # final check only
    planned_sentences: list[ReportSentence] = Field(default_factory=list)  # writer only
    output_schema_id: str | None = None
    output_schema: dict[str, Any] | None = None
    decoding: DecodingParams


class TextLLMResponse(_BackendModel):
    raw_output: str
    parsed: dict[str, Any] | None
    meta: CallMeta
