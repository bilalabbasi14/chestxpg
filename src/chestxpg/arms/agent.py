"""Arm B, the no-graph agent (spec v0.8 §9.1, §9.3; RQ v0.5 §4.3, §4.8; decision 0021).

The same VLM, guidance LLM, controller, tools and call cap as arm D, without a graph, coverage
invariants, evidence record, verifier or vocabulary; free text throughout. Per study:

1. **Draft**: the VLM writes Findings from the full image (arm A's text; rerun once after a
   failure, as arm A).
2. **Decision steps**, while the calls left can pay one more step, a tool and the revision: generic
   advice from the tool descriptions (the guidance LLM, length-capped as in arm D), then the
   controller chooses `zoom_left`, `zoom_right`, `second_read` or `finish`, naming the finding
   for a zoom; the second read is offered once per study, as its output cannot change. Advice
   that asserts a finding is discarded, by arm D's own rule. An inadmissible
   choice, or a zoom without a finding, is `invalid_choice` and ends the loop, as arm D falls
   back to proceed. A failed guidance call gives empty advice; a failed controller call ends
   the loop.
3. **The tool**: a zoom is one VLM question on that hemithorax's crop about the named finding,
   answered with arm D's assertion values (no retry; an unusable reply is "no usable answer");
   the second read is the classifier on the full image, each label with its probability and
   the threshold chosen on PILOT.
4. **Revision**, only if a tool ran: the VLM, with the full image, the draft and the check
   results, rewrites the Findings. `DRAFT(spec§9.1)`: the revision sees the image (the spec's
   "VLM draft -> ... -> revise" names the VLM). A failed or empty revision keeps the draft.

Every call counts against the cap, failed ones too (§9.3). Arm B's logs have their own files
(`agent_*`), so no reader of graph or single-pass runs mistakes them for its own.

The module imports no vocabulary, graph, executor or validation code: what arm B shares with
arm D (the crop names, the classifier thresholds, the advice cap, the advice checks) is passed
in as `AgentRules` by the runner script.
"""

import hashlib
import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Literal, Self, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from chestxpg.backends.protocols import VLM, Classifier, Controller, FreeTextVLM, GuidanceLLM
from chestxpg.backends.types import (
    AgentControllerContext,
    AgentControllerResponse,
    AgentGuidanceContext,
    AgentRevisionRequest,
    AgentZoomRequest,
    CallMeta,
    ClassifierReading,
    ClassifierRequest,
    DecodingParams,
    StateSummary,
    ToolResult,
    VLMFreeTextRequest,
)
from chestxpg.enums import Arm, Assertion, FailureCode, Outcome, Side, Split
from chestxpg.tracing import JsonlWriter, StudyTotals, check_smoke_split, utc_now
from chestxpg.tracing.writers import encode_line

# Template IDs (graphs/arm_templates.txt; config/templates/arm_b_v1.yaml)
DRAFT_TEMPLATE = "arm_b_draft_v1"
GUIDANCE_TEMPLATE = "arm_b_guidance_v1"
CONTROLLER_TEMPLATE = "arm_b_controller_v1"
ZOOM_TEMPLATE = "arm_b_zoom_v1"
REVISE_TEMPLATE = "arm_b_revise_v1"
SECOND_READ_TEMPLATE = "second_read_v1"  # the classifier tool, as arm D logs it
ZOOM_SCHEMA_ID = "arm_b_zoom"

# The actions (the tool descriptions in the arm-B set name exactly these)
ZOOM_LEFT, ZOOM_RIGHT, SECOND_READ, FINISH = "zoom_left", "zoom_right", "second_read", "finish"
ACTIONS = (ZOOM_LEFT, ZOOM_RIGHT, SECOND_READ, FINISH)
ZOOM_SIDES = {ZOOM_LEFT: Side.LEFT, ZOOM_RIGHT: Side.RIGHT}
ZOOM, SECOND_READ_TOOL = "zoom", "second_read"
ZOOM_ANSWERS = (
    Assertion.ABSENT,
    Assertion.PRESENT_DEFINITE,
    Assertion.PRESENT_PROBABLE,
    Assertion.INDETERMINATE,
)
STEP_CALLS = 2  # guidance and controller
TOOL_CALLS = 1  # each tool is one call (the tool descriptions say so)
REVISION_CALLS = 1

AGENT_ARMS = frozenset({Arm.B})
AGENT_FILES = {
    "manifest": "agent_manifest.json",
    "call": "agent_calls.jsonl",
    "step": "agent_steps.jsonl",
    "study": "agent_studies.jsonl",
}
DECODING = DecodingParams(temperature=0)  # §9.2
_STUDY_HASH = r"^[0-9a-f]{64}$"
CallKind = Literal["draft", "guidance", "controller", "zoom", "second_read", "revision"]


@dataclass(frozen=True)
class AgentRules:
    """What arm B shares with arm D, passed in by the runner (decision 0021)."""

    max_calls: int  # §9.3: arm D's mean realised calls on PILOT
    crops: Mapping[Side, str]  # the crop input names for the two hemithoraces
    thresholds: Mapping[str, float]  # classifier label -> threshold (spec §20 #39)
    advice_max_new_tokens: int | None  # arm D's advice cap (§20 #26)
    asserts_finding: Callable[[str], bool]  # arm D's advice post-check (§4.3)
    suggested_action: Callable[[str], str | None]  # arm D's "Suggested action" reader


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AgentManifest(_Record):
    record_type: Literal["agent_manifest"] = "agent_manifest"
    log_schema: Literal[1] = 1
    run_id: str = Field(min_length=1)
    arm: Arm
    split: Split
    config: dict[str, Any] = Field(default_factory=dict)
    code_version: str | None = None
    started_at: str | None = None
    ended_at: str | None = None

    @field_validator("arm")
    @classmethod
    def _agent(cls, arm: Arm) -> Arm:
        if arm not in AGENT_ARMS:
            raise ValueError(f"an agent run is arm B, not arm {arm.value}")
        return arm

    @model_validator(mode="after")
    def _check_smoke(self) -> "AgentManifest":
        check_smoke_split(self.split, self.config)
        return self


class AgentCallRecord(_Record):
    record_type: Literal["agent_call"] = "agent_call"
    log_schema: Literal[1] = 1
    logged_at: str | None = None
    run_id: str
    arm: Arm
    split: Split
    study_hash: str = Field(pattern=_STUDY_HASH)
    step: int = Field(ge=0)  # 0: the draft; the revision takes the last step's number + 1
    kind: CallKind
    call_id: str
    template_id: str
    template_hash: str | None
    input_hash: str
    model_id: str
    model_revision: str
    quantisation: str | None
    decoding_params: DecodingParams
    seed: int | None
    raw_output: str  # the reply as written; the classifier's probabilities as JSON
    status: Outcome
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    latency_s: float = Field(ge=0)
    gpu_seconds: float | None = Field(ge=0)


class AgentStepRecord(_Record):
    record_type: Literal["agent_step"] = "agent_step"
    log_schema: Literal[1] = 1
    logged_at: str | None = None
    run_id: str
    study_hash: str = Field(pattern=_STUDY_HASH)
    step: int = Field(ge=1)
    advice: str  # as written, also when discarded
    advice_discarded: bool
    suggested: str | None
    action: str  # as the controller gave it
    finding: str
    chosen: str  # what ran: a tool, or finish (also after an invalid choice)
    failures: list[FailureCode] = Field(default_factory=list)
    result: ToolResult | None = None


class AgentStudyRecord(_Record):
    record_type: Literal["agent_study"] = "agent_study"
    log_schema: Literal[1] = 1
    logged_at: str | None = None
    run_id: str
    arm: Arm
    split: Split
    study_hash: str = Field(pattern=_STUDY_HASH)
    draft: str
    findings: str  # the text arm B is scored on
    revised: bool
    status: Outcome  # ok, or error when the draft failed twice
    failures: list[FailureCode] = Field(default_factory=list)
    steps: int = Field(ge=0)
    tools: list[str] = Field(default_factory=list)  # the tools run, in order
    guidance_calls: int = Field(ge=0)
    totals: StudyTotals


class AgentStudy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    study_id: str = Field(pattern=_STUDY_HASH)  # hashed, as every study in the logs
    image_ref: str


@dataclass(frozen=True)
class AgentBackends:
    vlm: VLM
    free_text: FreeTextVLM
    guidance: GuidanceLLM
    controller: Controller
    classifier: Classifier


@dataclass(frozen=True)
class AgentRun:
    manifest: AgentManifest
    calls: list[AgentCallRecord]
    steps: list[AgentStepRecord]
    studies: list[AgentStudyRecord]


class AgentTracer:
    """Writes one arm-B run directory. Refuses a non-empty directory. The manifest is written
    at once with `started_at`; `close()` rewrites it with `ended_at`."""

    def __init__(
        self, out_dir: Path, manifest: AgentManifest, *, clock: Callable[[], str] = utc_now
    ) -> None:
        if out_dir.exists() and any(out_dir.iterdir()):
            raise FileExistsError(f"{out_dir.name}: not empty")
        out_dir.mkdir(parents=True, exist_ok=True)
        self.out_dir = out_dir
        self._clock = clock
        self.manifest = manifest.model_copy(update={"started_at": clock()})
        self._write_manifest()
        self._writers = {
            kind: JsonlWriter(out_dir / AGENT_FILES[kind]) for kind in ("call", "step", "study")
        }

    def _write_manifest(self) -> None:
        (self.out_dir / AGENT_FILES["manifest"]).write_bytes(encode_line(self.manifest))

    def log(self, kind: str, record: _Record) -> None:
        self._writers[kind].write(record.model_copy(update={"logged_at": self._clock()}))

    def close(self) -> None:
        for writer in self._writers.values():
            writer.close()
        self.manifest = self.manifest.model_copy(update={"ended_at": self._clock()})
        self._write_manifest()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


class AgentZoomReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assertion: Literal["absent", "present_definite", "present_probable", "indeterminate"]
    side: str | None = None


def zoom_schema(side: Side) -> dict[str, Any]:
    """The zoom's reply schema: arm D's assertion values, the side of the crop if present."""
    schema = AgentZoomReply.model_json_schema()
    schema["properties"]["side"] = {"enum": [side.value]}
    return schema


def zoom_answer(parsed: Mapping[str, Any] | None) -> Assertion | None:
    """The assertion of a zoom reply, or None for an unusable one."""
    value = parsed.get("assertion") if parsed is not None else None
    return Assertion(value) if value in {a.value for a in ZOOM_ANSWERS} else None


class _Study:
    """One study's calls, steps and budget."""

    def __init__(
        self,
        study: AgentStudy,
        backends: AgentBackends,
        rules: AgentRules,
        tracer: AgentTracer,
    ) -> None:
        self.study = study
        self.backends = backends
        self.rules = rules
        self.tracer = tracer
        self.manifest = tracer.manifest
        self.calls: list[AgentCallRecord] = []
        self.failures: list[FailureCode] = []
        self.results: list[ToolResult] = []
        self.tools: list[str] = []
        self.guidance_calls = 0

    @property
    def left(self) -> int:
        return self.rules.max_calls - len(self.calls)

    def call_id(self, step: int, kind: str) -> str:
        return f"{self.study.study_id[:12]}-b{step}-{kind}-{len(self.calls) + 1}"

    def log_call(
        self,
        step: int,
        kind: CallKind,
        request: BaseModel,
        template_id: str,
        call: Callable[[], tuple[str, CallMeta]],
    ) -> tuple[str, Outcome]:
        common: dict[str, Any] = {
            "run_id": self.manifest.run_id,
            "arm": self.manifest.arm,
            "split": self.manifest.split,
            "study_hash": self.study.study_id,
            "step": step,
            "kind": kind,
            "call_id": getattr(request, "call_id", ""),
            "template_id": template_id,
            "input_hash": hashlib.sha256(request.model_dump_json().encode("utf-8")).hexdigest(),
        }
        try:
            raw, meta = call()
        except Exception:  # §5.2: a system failure; the call still counts and is logged
            record = AgentCallRecord(
                **common, template_hash=None, model_id="<unavailable>",
                model_revision="<unavailable>", quantisation=None, decoding_params=DECODING,
                seed=None, raw_output="", status=Outcome.ERROR, tokens_in=0, tokens_out=0,
                latency_s=0.0, gpu_seconds=None,
            )  # fmt: skip
            self.calls.append(record)
            self.tracer.log("call", record)
            self.failures.append(FailureCode.SYSTEM_FAIL)
            return "", Outcome.ERROR
        status = Outcome.OK if raw.strip() else Outcome.REFUSED
        record = AgentCallRecord(
            **common, template_hash=meta.template_hash, model_id=meta.model_id,
            model_revision=meta.model_revision, quantisation=meta.quantisation,
            decoding_params=meta.decoding, seed=meta.decoding.seed, raw_output=raw,
            status=status, tokens_in=meta.tokens_in, tokens_out=meta.tokens_out,
            latency_s=meta.latency_s, gpu_seconds=meta.gpu_seconds,
        )  # fmt: skip
        self.calls.append(record)
        self.tracer.log("call", record)
        return raw, status

    # -- the draft ---------------------------------------------------------------------------

    def draft(self) -> str | None:
        for _attempt in (1, 2):
            request = VLMFreeTextRequest(
                call_id=self.call_id(0, "draft"),
                template_id=DRAFT_TEMPLATE,
                image_ref=self.study.image_ref,
                decoding=DECODING,
            )
            raw, status = self.log_call(
                0, "draft", request, DRAFT_TEMPLATE, self._describe(request)
            )
            if status is Outcome.ERROR:
                continue
            return raw.strip()
        return None

    def _describe(self, request: VLMFreeTextRequest) -> Callable[[], tuple[str, CallMeta]]:
        return lambda: _text(self.backends.free_text.describe(request))

    # -- one decision step -------------------------------------------------------------------

    def step(self, number: int, draft: str) -> AgentStepRecord:
        failures: list[FailureCode] = []
        # the second read once per study: its output cannot change (round 1, decision 0021); the
        # guidance lists only the actions still available (round 2)
        actions = [a for a in ACTIONS if not (a == SECOND_READ and SECOND_READ in self.tools)]
        advice_decoding = DECODING.model_copy(
            update={"max_new_tokens": self.rules.advice_max_new_tokens}
        )
        g_ctx = AgentGuidanceContext(
            call_id=self.call_id(number, "guidance"),
            template_id=GUIDANCE_TEMPLATE,
            current_node=f"step {number}",
            state_summary=StateSummary(regions={}),
            tool_descriptions=None,
            draft_text=draft,
            tool_results=list(self.results),
            available=actions,
            decoding=advice_decoding,
        )
        self.guidance_calls += 1
        advice, status = self.log_call(
            number, "guidance", g_ctx, GUIDANCE_TEMPLATE,
            lambda: _advice(self.backends.guidance.generate(g_ctx)),
        )  # fmt: skip
        if status is Outcome.ERROR:
            failures.append(FailureCode.GUIDANCE_FAIL)
        suggested = self.rules.suggested_action(advice) if advice else None
        discarded = bool(advice) and self.rules.asserts_finding(advice)
        if discarded:
            failures.append(FailureCode.ADVICE_DISCARDED)
        c_ctx = AgentControllerContext(
            call_id=self.call_id(number, "controller"),
            template_id=CONTROLLER_TEMPLATE,
            state_summary=StateSummary(regions={}),
            advice="" if discarded else advice,
            # what is left for a tool after this call and the revision
            calls_remaining=max(self.left - 1 - REVISION_CALLS, 0),
            draft_text=draft,
            tool_results=list(self.results),
            decoding=DECODING,
        )
        reply: list[AgentControllerResponse] = []

        def choose() -> tuple[str, CallMeta]:
            response = self.backends.controller.choose(c_ctx, list(actions))
            chosen = (
                response
                if isinstance(response, AgentControllerResponse)
                else AgentControllerResponse(**response.model_dump())
            )
            reply.append(chosen)
            return chosen.raw_output or json.dumps(
                {"action": chosen.action, "finding": chosen.finding, "reason": chosen.reason}
            ), chosen.meta

        _, c_status = self.log_call(number, "controller", c_ctx, CONTROLLER_TEMPLATE, choose)
        action = reply[0].action if reply else ""
        finding = reply[0].finding if reply else ""
        chosen = action
        if c_status is Outcome.ERROR:
            chosen = FINISH
        elif action not in actions or (action in ZOOM_SIDES and not finding):
            failures.append(FailureCode.INVALID_CHOICE)
            chosen = FINISH
        result = None
        if chosen in ZOOM_SIDES:
            result = self.zoom(number, ZOOM_SIDES[chosen], finding)
        elif chosen == SECOND_READ:
            result = self.second_read(number)
        if result is not None:
            self.results.append(result)
            self.tools.append(chosen)
        self.failures.extend(failures)
        record = AgentStepRecord(
            run_id=self.manifest.run_id,
            study_hash=self.study.study_id,
            step=number,
            advice=advice,
            advice_discarded=discarded,
            suggested=suggested,
            action=action,
            finding=finding,
            chosen=chosen,
            failures=failures,
            result=result,
        )
        self.tracer.log("step", record)
        return record

    def zoom(self, number: int, side: Side, finding: str) -> ToolResult:
        request = AgentZoomRequest(
            call_id=self.call_id(number, "zoom"),
            template_id=ZOOM_TEMPLATE,
            image_ref=self.study.image_ref,
            crop=self.rules.crops[side],
            output_schema_id=ZOOM_SCHEMA_ID,
            output_schema=zoom_schema(side),
            finding_text=finding,
            decoding=DECODING,
        )
        parsed: list[Mapping[str, Any] | None] = []

        def query() -> tuple[str, CallMeta]:
            response = self.backends.vlm.query(request)
            parsed.append(response.parsed)
            return response.raw_output, response.meta

        _, status = self.log_call(number, "zoom", request, ZOOM_TEMPLATE, query)
        answer = zoom_answer(parsed[0]) if parsed else None
        if status is not Outcome.ERROR and answer is None:
            self.failures.append(FailureCode.PARSE_FAIL)
        return ToolResult(tool=ZOOM, side=side, finding=finding, assertion=answer)

    def second_read(self, number: int) -> ToolResult:
        request = ClassifierRequest(
            call_id=self.call_id(number, "second_read"), image_ref=self.study.image_ref
        )
        readings: list[ClassifierReading] = []

        def predict() -> tuple[str, CallMeta]:
            response = self.backends.classifier.predict(request)
            for label, threshold in self.rules.thresholds.items():
                if label in response.probabilities:
                    readings.append(
                        ClassifierReading(
                            label=label,
                            probability=response.probabilities[label],
                            threshold=threshold,
                        )
                    )
            return json.dumps(response.probabilities, sort_keys=True), response.meta

        self.log_call(number, "second_read", request, SECOND_READ_TEMPLATE, predict)
        return ToolResult(tool=SECOND_READ_TOOL, readings=readings)

    # -- the revision ------------------------------------------------------------------------

    def revise(self, number: int, draft: str) -> str | None:
        request = AgentRevisionRequest(
            call_id=self.call_id(number, "revision"),
            template_id=REVISE_TEMPLATE,
            image_ref=self.study.image_ref,
            draft_text=draft,
            tool_results=list(self.results),
            decoding=DECODING,
        )
        raw, status = self.log_call(
            number, "revision", request, REVISE_TEMPLATE, self._describe(request)
        )
        return raw.strip() if status is Outcome.OK else None


def run_agent(
    studies: Sequence[AgentStudy],
    backends: AgentBackends,
    rules: AgentRules,
    tracer: AgentTracer,
    *,
    timer: Callable[[], float] | None = None,
) -> list[AgentStudyRecord]:
    """Arm B on every study; returns the study records."""
    if rules.max_calls < 1 + REVISION_CALLS:
        raise ValueError("arm B's cap must pay at least the draft and the revision")
    clock = timer or time.monotonic
    records = []
    for study in studies:
        start = clock()
        run = _Study(study, backends, rules, tracer)
        draft = run.draft()
        steps = 0
        findings, revised = draft or "", False
        if draft is not None:
            while run.left >= STEP_CALLS + TOOL_CALLS + REVISION_CALLS:
                steps += 1
                if run.step(steps, draft).chosen == FINISH:
                    break
            if run.tools:
                text = run.revise(steps + 1, draft)
                if text:
                    findings, revised = text, True
        record = AgentStudyRecord(
            run_id=tracer.manifest.run_id,
            arm=tracer.manifest.arm,
            split=tracer.manifest.split,
            study_hash=study.study_id,
            draft=draft or "",
            findings=findings,
            revised=revised,
            status=Outcome.OK if draft is not None else Outcome.ERROR,
            failures=run.failures,
            steps=steps,
            tools=run.tools,
            guidance_calls=run.guidance_calls,
            totals=_totals(run.calls, clock() - start),
        )
        tracer.log("study", record)
        records.append(record)
    return records


def _text(response: Any) -> tuple[str, CallMeta]:
    return response.raw_output, response.meta


def _advice(response: Any) -> tuple[str, CallMeta]:
    return response.advice_text, response.meta


def _totals(calls: Sequence[AgentCallRecord], wall_clock_s: float) -> StudyTotals:
    gpu = [c.gpu_seconds for c in calls if c.gpu_seconds is not None]
    return StudyTotals(
        calls=len(calls),
        tokens_in=sum(c.tokens_in for c in calls),
        tokens_out=sum(c.tokens_out for c in calls),
        latency_s=sum(c.latency_s for c in calls),
        gpu_seconds=sum(gpu) if gpu else None,
        wall_clock_s=wall_clock_s,
    )


def is_agent_run(run_dir: Path) -> bool:
    return (run_dir / AGENT_FILES["manifest"]).is_file()


def load_agent_run(run_dir: Path) -> AgentRun:
    """The manifest and every record. Raises `ValueError` naming the file and line."""
    path = run_dir / AGENT_FILES["manifest"]
    try:
        manifest = AgentManifest.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        raise ValueError(f"{AGENT_FILES['manifest']}: not found") from None
    except ValueError:
        raise ValueError(f"{AGENT_FILES['manifest']}: not an agent manifest") from None
    return AgentRun(
        manifest=manifest,
        calls=_lines(run_dir, "call", AgentCallRecord),
        steps=_lines(run_dir, "step", AgentStepRecord),
        studies=_lines(run_dir, "study", AgentStudyRecord),
    )


_Line = TypeVar("_Line", bound=BaseModel)


def _lines(run_dir: Path, kind: str, model: type[_Line]) -> list[_Line]:
    name = AGENT_FILES[kind]
    path = run_dir / name
    if not path.is_file():
        return []
    records = []
    for number, line in enumerate(path.read_bytes().decode("utf-8").splitlines(), start=1):
        try:
            records.append(model.model_validate(json.loads(line)))
        except ValueError:
            raise ValueError(f"{name}: line {number}: not a {kind} record") from None
    return records
