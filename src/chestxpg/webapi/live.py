"""Live inference endpoints (Phase 4). Registered only when ``--live`` is passed.

Runs the executor in a background thread and streams step records to the frontend via
Server-Sent Events. When a real VLM backend is loaded (``--model-config``), it is used
for inference; otherwise the scripted backends from ``demo_run.py`` serve as a fallback.

A real-model run is arm D as it ran on TEST (decision 0013 amendment 2026-12-09): the frozen
seed graph with its own call cap, advisory quality flags and the OTHER placeholder words of
config/other_text.yaml, on an image of the server's images folder that the page names. The
template set is the one the server was started with (the frozen set is region_v8.yaml)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
import time
import uuid
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from chestxpg.backends.scripted import (
    ScriptedClassifier,
    ScriptedController,
    ScriptedGuidance,
    ScriptedTextLLM,
    ScriptedVLM,
)
from chestxpg.data import TEST_HASH_KEY, study_hash
from chestxpg.enums import Arm, Split
from chestxpg.executor import Backends, ExecutorConfig, StudyInput, execute
from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    DEFAULT_OTHER_TEXT,
    ClassifierLabel,
    QualityFlagUse,
    RunnerConfig,
    load_classifier_table,
    load_other_placeholders,
    standard_runners,
)
from chestxpg.executor.scripted import make_backends
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.tracing.records import CallRecord, DecisionRecord, StepRecord, StudyRecord
from chestxpg.tracing.writers import StepTracer
from chestxpg.validation import DEFAULT_TEMPLATE_MANIFEST, load_template_ids, validate
from chestxpg.vocab import Vocabulary, load_vocabulary

if TYPE_CHECKING:
    from chestxpg.models.build import ModelBackends

_log = logging.getLogger(__name__)

router = APIRouter(prefix="/live", tags=["live"])

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
VOCAB_PATH = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
GRAPH_ID = "seed-v0-draft"  # scripted runs: the draft seed with the DEMO-ONLY cap below
# real-model runs: the frozen seed graph arm D ran on PILOT and TEST, with its own cap
FROZEN_GRAPH_ID = "seed-v1"
DEMO_MAX_CALLS = 28
DEMO_RESERVED_FOR_GUARANTEED = 14

QUALITY = {
    "projection": "PA",
    "rotation": "none",
    "inspiration": "adequate",
    "penetration": "adequate",
    "affected_regions": [],
}


def _finding(
    region: str, concept: str, assertion: str, side: str = "n/a", zone: str = "n/a"
) -> dict[str, Any]:
    return {
        "region": region,
        "concept": concept,
        "assertion": assertion,
        "side": side,
        "zone": zone,
    }


def _yes_no(region: str, concept: str, answer: str = "absent") -> dict[str, Any]:
    return {"region": region, "concept": concept, "answer": answer}


@dataclass(frozen=True)
class _Scenario:
    name: str
    reads: dict[str, Any] = field(default_factory=dict)
    zooms: dict[str, Any] = field(default_factory=dict)
    guidance: tuple[str, ...] = ("Suggested action: none",)
    controller: tuple[str | None, ...] = ("proceed",)
    probabilities: dict[str, float] = field(default_factory=dict)

    @property
    def study_id(self) -> str:
        return study_hash(self.name, TEST_HASH_KEY)


SCENARIOS: dict[str, _Scenario] = {
    "normal": _Scenario(name="normal"),
    "effusion": _Scenario(
        name="effusion-left-indeterminate",
        reads={
            "pleura": {
                "findings": [_finding("pleura", "PLEURAL_EFFUSION", "indeterminate", "left")],
                "yes_no": [_yes_no("pleura", "PNEUMOTHORAX")],
            }
        },
        zooms={"zoom:PLEURAL_EFFUSION": {"assertion": "present_definite", "side": "left"}},
    ),
    "pneumothorax": _Scenario(
        name="pneumothorax-side-unspecified",
        reads={
            "pleura": {
                "findings": [_finding("pleura", "PNEUMOTHORAX", "indeterminate")],
                "yes_no": [
                    _yes_no("pleura", "PLEURAL_EFFUSION"),
                    _yes_no("pleura", "PNEUMOTHORAX", "indeterminate"),
                ],
            }
        },
        zooms={"zoom:PNEUMOTHORAX": {"assertion": "absent"}},
    ),
    "consolidation": _Scenario(
        name="consolidation-right-indeterminate",
        reads={
            "lung_right": {
                "findings": [_finding("lung_right", "CONSOLIDATION", "indeterminate", "right")],
                "yes_no": [
                    _yes_no("lung_right", "CONSOLIDATION", "indeterminate"),
                    _yes_no("lung_right", "PNEUMOTHORAX"),
                ],
            }
        },
        zooms={"zoom:CONSOLIDATION": {"assertion": "present_definite", "side": "right"}},
        guidance=("Re-read on the crop.\nSuggested action: zoom_consolidation_right",),
        controller=("zoom_consolidation_right",),
    ),
    "cardiomegaly": _Scenario(
        name="cardiomegaly-probable",
        reads={
            "heart": {
                "findings": [_finding("heart", "CARDIOMEGALY", "present_probable")],
                "yes_no": [_yes_no("heart", "CARDIOMEGALY", "present_probable")],
            }
        },
        guidance=("Suggested action: second_read_heart",),
        controller=("second_read_heart",),
        probabilities={"Cardiomegaly": 0.8},
    ),
    # Showcase-only: three findings, so the report shows each sentence form (definite,
    # probable, possible; side and zone). The demo run's SHOWCASE_SCENARIOS has its source.
    "multiple": _Scenario(
        name="multiple-findings",
        reads={
            "lung_left": {
                "findings": [
                    _finding("lung_left", "ATELECTASIS", "indeterminate", "left", "lower")
                ],
                "yes_no": [
                    _yes_no("lung_left", "CONSOLIDATION"),
                    _yes_no("lung_left", "PNEUMOTHORAX", "present_definite"),
                ],
            },
            "pleura": {
                "findings": [
                    _finding("pleura", "PNEUMOTHORAX", "present_definite", "left", "upper"),
                    _finding("pleura", "PLEURAL_EFFUSION", "present_probable", "left"),
                ],
                "yes_no": [
                    _yes_no("pleura", "PLEURAL_EFFUSION", "present_probable"),
                    _yes_no("pleura", "PNEUMOTHORAX", "present_definite"),
                ],
            },
        },
    ),
}


class LiveRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    ERROR = "error"


class LiveRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario: str = "normal"
    # None: the draft seed for a scripted run, the frozen seed for a real-model run
    graph_id: str | None = None
    image_ref: str | None = None


class LiveImage(BaseModel):
    """An image of the server's images folder a real-model run can read: its reference (the
    SHA-256 of its bytes) and its file name."""

    model_config = ConfigDict(extra="forbid")

    ref: str
    name: str


class LiveRunInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    status: LiveRunStatus
    created_at: str
    graph_id: str
    scenario: str
    backend_type: str
    steps_completed: int
    total_steps: int | None
    message: str


class _LiveTracer(StepTracer):
    """Captures log records and pushes them to an asyncio queue for SSE streaming.
    Pauses `step_delay_s` after each step, so the page can follow the run."""

    def __init__(
        self,
        queue: asyncio.Queue[dict[str, Any]],
        loop: asyncio.AbstractEventLoop,
        step_delay_s: float,
    ) -> None:
        self._queue = queue
        self._loop = loop
        self._step_delay_s = step_delay_s
        self._step_count = 0

    def _put(self, event_type: str, data: Any) -> None:
        asyncio.run_coroutine_threadsafe(
            self._queue.put({"type": event_type, "data": data}),
            self._loop,
        )

    def log_step(self, record: StepRecord) -> None:
        self._step_count += 1
        self._put("step", json.loads(record.model_dump_json()))
        if self._step_delay_s > 0:
            time.sleep(self._step_delay_s)

    def log_call(self, record: CallRecord) -> None:
        self._put("call", json.loads(record.model_dump_json()))

    def log_study(self, record: StudyRecord) -> None:
        self._put("study", json.loads(record.model_dump_json()))

    def log_decision(self, record: DecisionRecord) -> None:
        self._put("decision", json.loads(record.model_dump_json()))


@dataclass
class _LiveRun:
    run_id: str
    status: LiveRunStatus
    created_at: str
    graph_id: str
    scenario: str
    backend_type: str = "scripted"
    image_ref: str | None = None
    model_backends: ModelBackends | None = None
    step_delay_s: float = 0.0
    steps_completed: int = 0
    total_steps: int | None = None
    message: str = "Waiting to start"
    queue: asyncio.Queue[dict[str, Any]] = field(default_factory=lambda: asyncio.Queue())
    thread: threading.Thread | None = None


_runs: dict[str, _LiveRun] = {}


def _normal_reads(vocabulary: Vocabulary) -> dict[str, Any]:
    return {
        region: {
            "findings": [],
            "yes_no": [_yes_no(region, c) for c in vocabulary.question_set(region).yes_no_concepts],
        }
        for region in vocabulary.region_ids()
    }


def _demo_graph(graph: Any) -> Any:
    from chestxpg.graph.models import Budget

    budget = Budget(
        **{
            **graph.budget.model_dump(),
            "max_calls": DEMO_MAX_CALLS,
            "reserved_for_guaranteed": DEMO_RESERVED_FOR_GUARANTEED,
        }
    )
    return graph.model_copy(update={"budget": budget})


def _scripted_backends(
    scenario: _Scenario,
    vocabulary: Vocabulary,
) -> tuple[Backends, str]:
    """Build scripted backends for a scenario. Returns (backends, image_ref)."""
    normal = _normal_reads(vocabulary)
    scripts: dict[str, list[Any]] = {"quality_v1": [QUALITY]}
    for region, read in {**normal, **scenario.reads}.items():
        scripts[f"assess_region:{region}"] = [read]
    for template, reply in scenario.zooms.items():
        scripts[template] = [reply]
    backends = make_backends(
        ScriptedGuidance(list(scenario.guidance)),
        ScriptedController(list(scenario.controller)),
        vlm=ScriptedVLM(scripts),
        text_llm=ScriptedTextLLM(),
        classifier=ScriptedClassifier(scenario.probabilities),
    )
    return backends, "live"


def _real_backends(
    model_backends: ModelBackends,
    image_ref: str | None,
) -> tuple[Backends, str]:
    """Extract executor backends from the loaded model. Returns (backends, image_ref).
    When no image_ref is given, uses the first image in the store."""
    if image_ref is None:
        refs = model_backends.images.refs()
        if not refs:
            raise RuntimeError("No images available in the image store")
        image_ref = refs[0]
    return model_backends.executor_backends(), image_ref


def _runner_config(table: Mapping[str, ClassifierLabel], real_model: bool) -> RunnerConfig:
    """A real-model run uses arm D's TEST settings (advisory quality flags, the OTHER
    placeholder words); a scripted run keeps the demo run's defaults, as its bundles do."""
    if not real_model:
        return RunnerConfig(classifier_table=table)
    return RunnerConfig(
        classifier_table=table,
        quality_flags=QualityFlagUse.ADVISORY,
        other_placeholders=load_other_placeholders(REPO_ROOT / DEFAULT_OTHER_TEXT),
    )


def _run_executor(live_run: _LiveRun, loop: asyncio.AbstractEventLoop) -> None:
    """Runs the executor in a background thread."""
    try:
        live_run.status = LiveRunStatus.RUNNING
        live_run.message = "Loading vocabulary and graph…"

        vocabulary = load_vocabulary(VOCAB_PATH)
        registry = GraphRegistry(REPO_ROOT / DEFAULT_REGISTRY_DIR)
        graph = registry.get(live_run.graph_id)
        if live_run.model_backends is None:
            # Scripted runs use the DEMO-ONLY cap on an in-memory copy, as scripts/demo_run.py
            # does; validate that copy, the graph that runs, not the registered placeholder.
            graph = _demo_graph(graph)
        table = load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, vocabulary)

        result = validate(
            graph,
            vocabulary,
            load_template_ids(REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST),
            classifier_concepts={row.concept for row in table.values()},
        )
        if not result.ok:
            live_run.status = LiveRunStatus.ERROR
            live_run.message = f"Graph validation failed: {[f.message for f in result.failed]}"
            asyncio.run_coroutine_threadsafe(
                live_run.queue.put(
                    {"type": "error", "data": {"message": live_run.message}},
                ),
                loop,
            )
            return

        runners = standard_runners(
            vocabulary, _runner_config(table, live_run.model_backends is not None)
        )

        if live_run.model_backends is not None:
            _log.info("Using real model backends for run %s", live_run.run_id)
            live_run.message = "Running with real VLM…"
            backends, image_ref = _real_backends(
                live_run.model_backends,
                live_run.image_ref,
            )
            study_id = hashlib.sha256(
                (image_ref + live_run.run_id).encode(),
            ).hexdigest()
        else:
            scenario = SCENARIOS.get(live_run.scenario)
            if scenario is None:
                live_run.status = LiveRunStatus.ERROR
                live_run.message = f"Unknown scenario: {live_run.scenario}"
                asyncio.run_coroutine_threadsafe(
                    live_run.queue.put(
                        {"type": "error", "data": {"message": live_run.message}},
                    ),
                    loop,
                )
                return
            live_run.message = "Running with scripted backends…"
            backends, image_ref = _scripted_backends(scenario, vocabulary)
            study_id = scenario.study_id

        tracer = _LiveTracer(live_run.queue, loop, live_run.step_delay_s)
        live_run.message = "Executing pipeline…"

        execute(
            graph,
            StudyInput(
                study_id=study_id,
                split=Split.DEV,
                arm=Arm.D,
                image_ref=image_ref,
            ),
            vocabulary=vocabulary,
            backends=backends,
            tracer=tracer,
            runners=runners,
            config=ExecutorConfig(run_id=live_run.run_id),
        )

        live_run.status = LiveRunStatus.COMPLETED
        live_run.steps_completed = tracer._step_count
        live_run.message = "Pipeline completed"
        asyncio.run_coroutine_threadsafe(
            live_run.queue.put(
                {"type": "done", "data": {"message": "Pipeline completed"}},
            ),
            loop,
        )

    except Exception as e:
        live_run.status = LiveRunStatus.ERROR
        live_run.message = f"Execution error: {e}"
        asyncio.run_coroutine_threadsafe(
            live_run.queue.put({"type": "error", "data": {"message": str(e)}}),
            loop,
        )


def _get_model_backends(request: Request) -> ModelBackends | None:
    return getattr(request.app.state, "model_backends", None)


@router.get("/status")
def live_status(request: Request) -> dict[str, Any]:
    mb = _get_model_backends(request)
    backend_type = "model" if mb is not None else "scripted"
    model_id = mb.config.vlm.model_id if mb is not None else None
    return {
        "live_mode": True,
        "backend_available": True,
        "backend_type": backend_type,
        "model_id": model_id,
        "message": f"Live mode active ({backend_type} backends)"
        + (f" — {model_id}" if model_id else ""),
    }


@router.get("/images")
def list_images(request: Request) -> list[LiveImage]:
    """The images a real-model run can read, by file name; none with scripted backends."""
    mb = _get_model_backends(request)
    if mb is None:
        return []
    return [LiveImage(ref=ref, name=mb.images.path(ref).name) for ref in mb.images.refs()]


@router.get("/scenarios")
def list_scenarios() -> list[dict[str, str]]:
    return [{"id": k, "name": v.name} for k, v in SCENARIOS.items()]


@router.post("/run")
async def start_live_run(body: LiveRunRequest, request: Request) -> LiveRunInfo:
    # Async, so it runs on the server's event loop: the executor thread posts its events there.
    # A sync handler runs in a worker thread, which has no event loop to hand over.
    mb = _get_model_backends(request)
    backend_type = "model" if mb is not None else "scripted"

    if mb is None and body.scenario not in SCENARIOS:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown scenario: {body.scenario}",
        )
    if mb is not None and body.image_ref is not None and body.image_ref not in mb.images.refs():
        raise HTTPException(status_code=400, detail="Unknown image")
    graph_id = body.graph_id or (GRAPH_ID if mb is None else FROZEN_GRAPH_ID)

    run_id = str(uuid.uuid4())[:8]
    now = datetime.now(UTC).isoformat()
    loop = asyncio.get_running_loop()

    live_run = _LiveRun(
        run_id=run_id,
        status=LiveRunStatus.PENDING,
        created_at=now,
        graph_id=graph_id,
        scenario=body.scenario,
        backend_type=backend_type,
        image_ref=body.image_ref,
        model_backends=mb,
        # display pacing for scripted runs only; a real model sets its own pace
        step_delay_s=request.app.state.settings.live_step_delay_s if mb is None else 0.0,
    )
    _runs[run_id] = live_run

    thread = threading.Thread(
        target=_run_executor,
        args=(live_run, loop),
        daemon=True,
    )
    live_run.thread = thread
    thread.start()

    return LiveRunInfo(
        run_id=run_id,
        status=live_run.status,
        created_at=now,
        graph_id=graph_id,
        scenario=body.scenario,
        backend_type=backend_type,
        steps_completed=0,
        total_steps=None,
        message="Run started",
    )


def _run_info(live_run: _LiveRun) -> LiveRunInfo:
    return LiveRunInfo(
        run_id=live_run.run_id,
        status=live_run.status,
        created_at=live_run.created_at,
        graph_id=live_run.graph_id,
        scenario=live_run.scenario,
        backend_type=live_run.backend_type,
        steps_completed=live_run.steps_completed,
        total_steps=live_run.total_steps,
        message=live_run.message,
    )


@router.get("/run/{run_id}")
def get_live_run(run_id: str) -> LiveRunInfo:
    live_run = _runs.get(run_id)
    if live_run is None:
        raise HTTPException(status_code=404, detail=f"Live run {run_id} not found")
    return _run_info(live_run)


async def _event_stream(live_run: _LiveRun, request: Request) -> AsyncIterator[str]:
    """Yields SSE events from the run's queue until done or error."""
    while True:
        if await request.is_disconnected():
            break
        try:
            event = await asyncio.wait_for(live_run.queue.get(), timeout=1.0)
        except TimeoutError:
            yield ":\n\n"
            continue
        event_type = event["type"]
        data = json.dumps(event["data"], ensure_ascii=False)
        yield f"event: {event_type}\ndata: {data}\n\n"
        if event_type in ("done", "error"):
            break


@router.get("/run/{run_id}/events")
async def live_run_events(run_id: str, request: Request) -> StreamingResponse:
    live_run = _runs.get(run_id)
    if live_run is None:
        raise HTTPException(status_code=404, detail=f"Live run {run_id} not found")
    return StreamingResponse(
        _event_stream(live_run, request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.delete("/run/{run_id}")
def cancel_live_run(run_id: str) -> LiveRunInfo:
    live_run = _runs.get(run_id)
    if live_run is None:
        raise HTTPException(status_code=404, detail=f"Live run {run_id} not found")
    live_run.status = LiveRunStatus.CANCELLED
    live_run.message = "Cancelled by user"
    return _run_info(live_run)
