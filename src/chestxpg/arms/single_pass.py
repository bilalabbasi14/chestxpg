"""Arm A, the single pass (spec v0.7 §9.1, §5.2, §12.3; decision 0016).

The VLM writes Findings from the full image in one free-text call. Arm A has no graph, no
vocabulary and no evidence state, so its logs have their own minimal shape, in their own files
of one run directory, so that a graph run's reader never mistakes them for its own:

- `arm_manifest.json`: run ID, arm, split, configuration (backend kind, models, templates),
  code version, start and end times;
- `arm_calls.jsonl`: one record per call, with the §12.3 fields that apply to a graph-less call
  (no graph, vocabulary, node or step);
- `arm_studies.jsonl`: one record per study: the Findings text, the outcome, the failures, the
  attempts and the totals.

Failure handling follows §5.2 where it applies. A call that raises is logged with status
`error` and the study is rerun once; a recovered study still records `system_fail`, and after a
second failure its Findings are empty. An empty reply is a refusal: empty Findings, no retry,
since there is nothing to parse and so no stricter retry to make. Otherwise the Findings are
the reply with surrounding whitespace removed.
"""

import hashlib
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Literal, Self, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from chestxpg.backends.protocols import FreeTextVLM
from chestxpg.backends.types import DecodingParams, VLMFreeTextRequest
from chestxpg.enums import Arm, FailureCode, Outcome, Split
from chestxpg.tracing import JsonlWriter, StudyTotals, check_smoke_split, utc_now
from chestxpg.tracing.writers import encode_line

ARM_A_TEMPLATE_ID = "arm_a_findings_v1"  # in graphs/arm_templates.txt (decision 0017)
SINGLE_PASS_ARMS = frozenset({Arm.A})
SINGLE_PASS_LOG_SCHEMA = 1
SINGLE_PASS_FILES = {
    "manifest": "arm_manifest.json",
    "call": "arm_calls.jsonl",
    "study": "arm_studies.jsonl",
}
DECODING = DecodingParams(temperature=0)  # §9.2
_STUDY_HASH = r"^[0-9a-f]{64}$"
_CALL_ID_FORMAT = "{study:.12}-a{attempt}"


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SinglePassManifest(_Record):
    record_type: Literal["single_pass_manifest"] = "single_pass_manifest"
    log_schema: Literal[1] = 1  # SINGLE_PASS_LOG_SCHEMA
    run_id: str = Field(min_length=1)
    arm: Arm
    split: Split
    config: dict[str, Any] = Field(default_factory=dict)
    code_version: str | None = None
    started_at: str | None = None
    ended_at: str | None = None

    @field_validator("arm")
    @classmethod
    def _graph_less(cls, arm: Arm) -> Arm:
        if arm not in SINGLE_PASS_ARMS:
            raise ValueError(f"a single-pass run is arm A, not arm {arm.value}")
        return arm

    @model_validator(mode="after")
    def _check_smoke(self) -> "SinglePassManifest":
        check_smoke_split(self.split, self.config)
        return self


class SinglePassCallRecord(_Record):
    record_type: Literal["single_pass_call"] = "single_pass_call"
    log_schema: Literal[1] = 1  # SINGLE_PASS_LOG_SCHEMA
    logged_at: str | None = None
    run_id: str
    arm: Arm
    split: Split
    study_hash: str = Field(pattern=_STUDY_HASH)
    attempt: int = Field(ge=1)
    call_id: str
    template_id: str
    template_hash: str | None
    input_hash: str
    model_id: str
    model_revision: str
    quantisation: str | None
    decoding_params: DecodingParams
    seed: int | None
    raw_output: str
    parsed_output: None = None  # free text: nothing is parsed
    status: Outcome
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    latency_s: float = Field(ge=0)
    gpu_seconds: float | None = Field(ge=0)


class SinglePassStudyRecord(_Record):
    record_type: Literal["single_pass_study"] = "single_pass_study"
    log_schema: Literal[1] = 1  # SINGLE_PASS_LOG_SCHEMA
    logged_at: str | None = None
    run_id: str
    arm: Arm
    split: Split
    study_hash: str = Field(pattern=_STUDY_HASH)
    findings: str  # the report text arm A is scored on; "" after a refusal or two failures
    status: Outcome  # ok, refused or error
    failures: list[FailureCode] = Field(default_factory=list)
    attempts: int = Field(ge=1)
    totals: StudyTotals


class SinglePassStudy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    study_id: str = Field(pattern=_STUDY_HASH)  # hashed, as every study in the logs
    image_ref: str  # the image file's hash


@dataclass(frozen=True)
class SinglePassRun:
    manifest: SinglePassManifest
    calls: list[SinglePassCallRecord]
    studies: list[SinglePassStudyRecord]


class SinglePassTracer:
    """Writes one single-pass run directory. Refuses a non-empty directory. The manifest is
    written at once with `started_at`; `close()` rewrites it with `ended_at`."""

    def __init__(
        self, out_dir: Path, manifest: SinglePassManifest, *, clock: Callable[[], str] = utc_now
    ) -> None:
        if out_dir.exists() and any(out_dir.iterdir()):
            raise FileExistsError(f"{out_dir.name}: not empty")
        out_dir.mkdir(parents=True, exist_ok=True)
        self.out_dir = out_dir
        self._clock = clock
        self.manifest = manifest.model_copy(update={"started_at": clock()})
        self._write_manifest()
        self._calls = JsonlWriter(out_dir / SINGLE_PASS_FILES["call"])
        self._studies = JsonlWriter(out_dir / SINGLE_PASS_FILES["study"])

    def _write_manifest(self) -> None:
        path = self.out_dir / SINGLE_PASS_FILES["manifest"]
        path.write_bytes(encode_line(self.manifest))

    def log_call(self, record: SinglePassCallRecord) -> None:
        self._calls.write(record.model_copy(update={"logged_at": self._clock()}))

    def log_study(self, record: SinglePassStudyRecord) -> None:
        self._studies.write(record.model_copy(update={"logged_at": self._clock()}))

    def close(self) -> None:
        self._calls.close()
        self._studies.close()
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


def run_single_pass(
    studies: Sequence[SinglePassStudy],
    vlm: FreeTextVLM,
    tracer: SinglePassTracer,
    *,
    template_id: str = ARM_A_TEMPLATE_ID,
    timer: Callable[[], float] | None = None,
) -> list[SinglePassStudyRecord]:
    """One free-text call per study, rerun once after a failure (§5.2); returns the records."""
    clock = timer or time.monotonic
    manifest = tracer.manifest
    records = []
    for study in studies:
        start = clock()
        calls: list[SinglePassCallRecord] = []
        failures: list[FailureCode] = []
        findings, status = "", Outcome.ERROR
        for attempt in (1, 2):
            request = VLMFreeTextRequest(
                call_id=_CALL_ID_FORMAT.format(study=study.study_id, attempt=attempt),
                template_id=template_id,
                image_ref=study.image_ref,
                decoding=DECODING,
            )
            call = _call(vlm, request, manifest, study.study_id, attempt)
            calls.append(call)
            tracer.log_call(call)
            if call.status is Outcome.ERROR:
                failures.append(FailureCode.SYSTEM_FAIL)
                continue
            status = call.status
            findings = call.raw_output.strip()
            break
        record = SinglePassStudyRecord(
            run_id=manifest.run_id,
            arm=manifest.arm,
            split=manifest.split,
            study_hash=study.study_id,
            findings=findings,
            status=status,
            failures=failures,
            attempts=len(calls),
            totals=_totals(calls, clock() - start),
        )
        tracer.log_study(record)
        records.append(record)
    return records


def _call(
    vlm: FreeTextVLM,
    request: VLMFreeTextRequest,
    manifest: SinglePassManifest,
    study_hash: str,
    attempt: int,
) -> SinglePassCallRecord:
    common: dict[str, Any] = {
        "run_id": manifest.run_id,
        "arm": manifest.arm,
        "split": manifest.split,
        "study_hash": study_hash,
        "attempt": attempt,
        "call_id": request.call_id,
        "template_id": request.template_id,
        "input_hash": hashlib.sha256(request.model_dump_json().encode("utf-8")).hexdigest(),
    }
    try:
        response = vlm.describe(request)
    except Exception:  # §5.2: a system failure; the call still counts and is logged
        return SinglePassCallRecord(
            **common,
            template_hash=None,
            model_id="<unavailable>",
            model_revision="<unavailable>",
            quantisation=None,
            decoding_params=request.decoding,
            seed=request.decoding.seed,
            raw_output="",
            status=Outcome.ERROR,
            tokens_in=0,
            tokens_out=0,
            latency_s=0.0,
            gpu_seconds=None,
        )
    meta = response.meta
    return SinglePassCallRecord(
        **common,
        template_hash=meta.template_hash,
        model_id=meta.model_id,
        model_revision=meta.model_revision,
        quantisation=meta.quantisation,
        decoding_params=meta.decoding,
        seed=meta.decoding.seed,
        raw_output=response.raw_output,
        status=Outcome.OK if response.raw_output.strip() else Outcome.REFUSED,
        tokens_in=meta.tokens_in,
        tokens_out=meta.tokens_out,
        latency_s=meta.latency_s,
        gpu_seconds=meta.gpu_seconds,
    )


def _totals(calls: Sequence[SinglePassCallRecord], wall_clock_s: float) -> StudyTotals:
    gpu = [c.gpu_seconds for c in calls if c.gpu_seconds is not None]
    return StudyTotals(
        calls=len(calls),
        tokens_in=sum(c.tokens_in for c in calls),
        tokens_out=sum(c.tokens_out for c in calls),
        latency_s=sum(c.latency_s for c in calls),
        gpu_seconds=sum(gpu) if gpu else None,
        wall_clock_s=wall_clock_s,
    )


def is_single_pass_run(run_dir: Path) -> bool:
    return (run_dir / SINGLE_PASS_FILES["manifest"]).is_file()


def load_single_pass_run(run_dir: Path) -> SinglePassRun:
    """The manifest and every record. Raises `ValueError` naming the file and line."""
    manifest_path = run_dir / SINGLE_PASS_FILES["manifest"]
    try:
        manifest = SinglePassManifest.model_validate_json(manifest_path.read_bytes())
    except FileNotFoundError:
        raise ValueError(f"{SINGLE_PASS_FILES['manifest']}: not found") from None
    except ValueError:
        raise ValueError(f"{SINGLE_PASS_FILES['manifest']}: not a single-pass manifest") from None
    return SinglePassRun(
        manifest=manifest,
        calls=_lines(run_dir, "call", SinglePassCallRecord),
        studies=_lines(run_dir, "study", SinglePassStudyRecord),
    )


_Line = TypeVar("_Line", bound=BaseModel)


def _lines(run_dir: Path, kind: str, model: type[_Line]) -> list[_Line]:
    name = SINGLE_PASS_FILES[kind]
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
