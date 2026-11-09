"""Run, study and step endpoints (spec §12.3; decisions 0011, 0013). Runs are read with
`load_run`; measures with `measure_log`, which writes nothing (W1).

A smoke-test run (split SMOKE, decision 0016) is not measured: the API does not ask for it. The
run list shows it with its manifest and an `error` saying so, its summary is refused (409), and
its studies and steps can still be read."""

from collections import Counter
from pathlib import Path

from fastapi import APIRouter, HTTPException

from chestxpg.enums import RegionStatus, Split
from chestxpg.tracing import (
    BackendKind,
    RunLog,
    RunLogError,
    StepKind,
    StudyRecord,
    load_run,
    measure_log,
)
from chestxpg.webapi.graphs import Res
from chestxpg.webapi.models import (
    RunDetail,
    RunList,
    RunListItem,
    StudyList,
    StudyOverview,
    StudySteps,
)
from chestxpg.webapi.safety import checked_study_hash, not_found, run_dir, run_names
from chestxpg.webapi.steps import study_steps

router = APIRouter()

SMOKE_RUN = "a smoke-test run (split SMOKE): not measured, its numbers are not results"


def _load(runs_dir: Path, run: str) -> RunLog:
    try:
        return load_run(run_dir(runs_dir, run))
    except RunLogError:
        raise not_found("readable run") from None


def _list_item(runs_dir: Path, name: str) -> RunListItem:
    try:
        run = load_run(runs_dir / name)
    except RunLogError as e:
        return RunListItem(run=name, error=str(e))
    manifest = run.manifest
    if manifest.split is Split.SMOKE:
        return RunListItem(
            run=name,
            run_id=manifest.run_id,
            arm=manifest.arm,
            split=manifest.split,
            graph_id=manifest.graph_id,
            graph_sha256=manifest.graph_sha256,
            vocabulary_sha256=manifest.vocabulary_sha256,
            code_version=manifest.code_version,
            started_at=manifest.started_at,
            ended_at=manifest.ended_at,
            log_schema=manifest.log_schema,
            n_studies=len(run.studies),
            steps_available=run.steps is not None,
            problems=list(run.problems),
            error=SMOKE_RUN,
        )
    measured = measure_log(run)
    return RunListItem(
        run=name,
        run_id=manifest.run_id,
        arm=manifest.arm,
        split=manifest.split,
        graph_id=manifest.graph_id,
        graph_sha256=manifest.graph_sha256,
        vocabulary_sha256=manifest.vocabulary_sha256,
        code_version=manifest.code_version,
        started_at=manifest.started_at,
        ended_at=manifest.ended_at,
        log_schema=manifest.log_schema,
        backend_kind=measured.backend_kind,
        simulated=measured.backend_kind is BackendKind.SCRIPTED,
        n_studies=len(run.studies),
        steps_available=run.steps is not None,
        problems=measured.problems,
    )


@router.get("/runs", response_model=RunList)
def list_runs(res: Res) -> RunList:
    runs_dir = res.settings.runs_dir
    return RunList(runs=[_list_item(runs_dir, name) for name in run_names(runs_dir)])


@router.get("/runs/{run}", response_model=RunDetail)
def get_run(res: Res, run: str) -> RunDetail:
    log = _load(res.settings.runs_dir, run)
    if log.manifest.split is Split.SMOKE:
        raise HTTPException(status_code=409, detail=SMOKE_RUN)
    vocabulary = res.vocabulary
    summary = measure_log(
        log, vocabulary=vocabulary if vocabulary.sha256 == log.manifest.vocabulary_sha256 else None
    )
    return RunDetail(
        run=run,
        manifest=log.manifest,
        backend_kind=summary.backend_kind,
        simulated=summary.backend_kind is BackendKind.SCRIPTED,
        steps_available=log.steps is not None,
        problems=summary.problems,
        summary=summary,
    )


def _overview(run: RunLog, study: StudyRecord) -> StudyOverview:
    state = study.final_state
    statuses = Counter(rs.status for rs in state.regions.values())
    attempts = None
    if run.steps is not None:
        attempts = sum(
            1
            for s in run.steps
            if s.study_hash == study.study_hash and s.kind is StepKind.STUDY_START
        )
    return StudyOverview(
        study_hash=study.study_hash,
        graph_id=study.graph_id,
        final_outcome=study.path[-1].outcome if study.path else None,
        path_steps=len(study.path),
        attempts=attempts,
        failure_codes=[f.code for f in state.failures],
        regions_assessed=statuses[RegionStatus.ASSESSED],
        regions_not_assessed=statuses[RegionStatus.NOT_ASSESSED],
        study_normal=state.derived.study_normal,
        report_sentences=len(state.report.sentences) if state.report is not None else 0,
        calls=study.totals.calls,
    )


@router.get("/runs/{run}/studies", response_model=StudyList)
def list_studies(res: Res, run: str) -> StudyList:
    log = _load(res.settings.runs_dir, run)
    return StudyList(run=run, studies=[_overview(log, s) for s in log.studies])


def _study(log: RunLog, value: str) -> StudyRecord:
    wanted = checked_study_hash(value)
    for study in log.studies:
        if study.study_hash == wanted:
            return study
    raise not_found("study")


@router.get("/runs/{run}/studies/{study_hash}", response_model=StudyRecord)
def get_study(res: Res, run: str, study_hash: str) -> StudyRecord:
    return _study(_load(res.settings.runs_dir, run), study_hash)


@router.get("/runs/{run}/studies/{study_hash}/steps", response_model=StudySteps)
def get_study_steps(res: Res, run: str, study_hash: str) -> StudySteps:
    log = _load(res.settings.runs_dir, run)
    return study_steps(run, log, _study(log, study_hash))
