"""Optional live inference endpoints (Phase 4). Registered only when the server starts
with ``live_mode=True`` in its settings; the default read-only API never includes them.

    POST /api/v1/live/run         — start a new live study
    GET  /api/v1/live/run/{id}    — status and partial results
    GET  /api/v1/live/run/{id}/events — SSE stream of step records
    DELETE /api/v1/live/run/{id}  — cancel

These endpoints are stubs: they return structured responses showing the live mode is
available but require a GPU backend (MedGemma-4B) to perform actual inference. When no
backend is configured, they return a 503 with a message pointing to the demo cases."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

router = APIRouter(prefix="/live", tags=["live"])


class LiveRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    ERROR = "error"


class LiveRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image_source: str = "demo"
    graph_id: str = "seed-v0-draft"
    arm: str = "D"


class LiveRunInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    status: LiveRunStatus
    created_at: str
    graph_id: str
    arm: str
    steps_completed: int
    total_steps: int | None
    message: str


_NO_BACKEND = (
    "Live inference requires a GPU backend with MedGemma-4B. "
    "Use the demo cases at /demo for a pre-recorded walkthrough."
)

_runs: dict[str, dict[str, Any]] = {}


def _has_backend() -> bool:
    """Check whether a live VLM backend is reachable. Currently always False (stub)."""
    return False


@router.get("/status")
def live_status() -> dict[str, Any]:
    return {
        "live_mode": True,
        "backend_available": _has_backend(),
        "message": "Live mode active" if _has_backend() else _NO_BACKEND,
    }


@router.post("/run")
def start_live_run(request: LiveRunRequest) -> LiveRunInfo:
    if not _has_backend():
        raise HTTPException(status_code=503, detail=_NO_BACKEND)
    run_id = str(uuid.uuid4())
    now = datetime.now(UTC).isoformat()
    info: dict[str, Any] = {
        "run_id": run_id,
        "status": LiveRunStatus.PENDING,
        "created_at": now,
        "graph_id": request.graph_id,
        "arm": request.arm,
        "steps_completed": 0,
        "total_steps": None,
        "message": "Run created, waiting for backend",
    }
    _runs[run_id] = info
    return LiveRunInfo(**info)


@router.get("/run/{run_id}")
def get_live_run(run_id: str) -> LiveRunInfo:
    info = _runs.get(run_id)
    if info is None:
        raise HTTPException(status_code=404, detail=f"Live run {run_id} not found")
    return LiveRunInfo(**info)


@router.delete("/run/{run_id}")
def cancel_live_run(run_id: str) -> LiveRunInfo:
    info = _runs.get(run_id)
    if info is None:
        raise HTTPException(status_code=404, detail=f"Live run {run_id} not found")
    info["status"] = LiveRunStatus.CANCELLED
    info["message"] = "Cancelled by user"
    return LiveRunInfo(**info)
