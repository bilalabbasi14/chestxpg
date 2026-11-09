"""Smoke-test runs have their own split (decision 0016 amendment 2026-11-10): `SMOKE`, allowed
only in a manifest marked `smoke_test: true`, and a smoke-test manifest must use it. The
measures refuse a smoke run unless the caller explicitly allows it, so that a smoke test's
numbers never pass for results; the reviewer API, which does not ask, lists such a run without
measures and refuses its summary."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from chestxpg.arms import SinglePassManifest
from chestxpg.enums import Arm, Split
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.tracing import (
    BACKEND_KIND,
    SMOKE_TEST,
    RunManifest,
    TracingError,
    load_run,
    measure_log,
    measure_run,
    summarize,
)
from chestxpg.tracing.__main__ import main as tracing_main
from chestxpg.tracing.measures import SUMMARY_JSON, SUMMARY_MD
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.runs import scripted_run

pytestmark = pytest.mark.integrity

HASHES = [f"{n:064x}" for n in (1, 2)]
SMOKE = {SMOKE_TEST: True}


@pytest.fixture(scope="module")
def smoke_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return scripted_run(
        tmp_path_factory.mktemp("smoke"),
        HASHES,
        run_id="smoke-run",
        split=Split.SMOKE,
        config=SMOKE,
    )


@pytest.fixture(scope="module")
def pilot_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return scripted_run(
        tmp_path_factory.mktemp("pilot"), HASHES, run_id="pilot-run", split=Split.PILOT
    )


# ---------------------------------------------------------------------------
# the split and its manifest
# ---------------------------------------------------------------------------


def _manifest(split: Split, config: dict[str, Any]) -> RunManifest:
    graph = GraphRegistry(REPO_ROOT / DEFAULT_REGISTRY_DIR).get("seed-v0-draft")
    return RunManifest.for_run(
        run_id="r",
        arm=Arm.D,
        split=split,
        graph=graph,
        vocabulary=load_vocabulary(SPEC_VOCAB_PATH),
        config=config,
    )


def test_the_smoke_split_needs_a_smoke_test_manifest() -> None:
    assert _manifest(Split.SMOKE, SMOKE).split is Split.SMOKE
    with pytest.raises(ValidationError, match="smoke_test"):
        _manifest(Split.SMOKE, {})
    with pytest.raises(ValidationError, match="smoke_test"):
        _manifest(Split.SMOKE, {SMOKE_TEST: "yes"})


def test_a_smoke_test_manifest_needs_the_smoke_split() -> None:
    """Otherwise a smoke run could pass for a PILOT run and reach the measures."""
    with pytest.raises(ValidationError, match="SMOKE"):
        _manifest(Split.PILOT, SMOKE)
    assert _manifest(Split.PILOT, {SMOKE_TEST: False}).split is Split.PILOT


def test_the_single_pass_manifest_has_the_same_rule() -> None:
    assert SinglePassManifest(run_id="a", arm=Arm.A, split=Split.SMOKE, config=SMOKE)
    with pytest.raises(ValidationError, match="smoke_test"):
        SinglePassManifest(run_id="a", arm=Arm.A, split=Split.SMOKE)
    with pytest.raises(ValidationError, match="SMOKE"):
        SinglePassManifest(run_id="a", arm=Arm.A, split=Split.PILOT, config=SMOKE)


def test_a_smoke_run_s_records_carry_the_split(smoke_run: Path) -> None:
    run = load_run(smoke_run)

    assert run.manifest.split is Split.SMOKE
    assert {c.split for c in run.calls} == {s.split for s in run.studies} == {Split.SMOKE}


# ---------------------------------------------------------------------------
# the measures
# ---------------------------------------------------------------------------


def test_the_measures_refuse_a_smoke_run(smoke_run: Path) -> None:
    with pytest.raises(TracingError, match="smoke"):
        measure_log(load_run(smoke_run))
    with pytest.raises(TracingError, match="smoke"):
        measure_run(smoke_run)


def test_summarize_refuses_a_smoke_run_and_writes_nothing(smoke_run: Path) -> None:
    with pytest.raises(TracingError, match="smoke"):
        summarize(smoke_run)

    assert not (smoke_run / SUMMARY_JSON).exists() and not (smoke_run / SUMMARY_MD).exists()


def test_a_smoke_run_is_measured_only_when_asked_and_says_so(tmp_path: Path) -> None:
    run_dir = scripted_run(tmp_path, HASHES, run_id="asked", split=Split.SMOKE, config=SMOKE)

    summary = summarize(run_dir, allow_smoke=True)

    assert summary.smoke_test is True
    assert "SMOKE TEST" in (run_dir / SUMMARY_MD).read_text(encoding="utf-8")


def test_other_runs_are_measured_as_before(pilot_run: Path) -> None:
    summary = measure_run(pilot_run)

    assert summary.smoke_test is False
    assert len(summary.groups) == 1


def test_the_command_line_refuses_a_smoke_run_unless_asked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = scripted_run(tmp_path, HASHES, run_id="cli", split=Split.SMOKE, config=SMOKE)

    assert tracing_main(["summarize", str(run_dir)]) == 2
    assert "--allow-smoke" in capsys.readouterr().err
    assert tracing_main(["summarize", str(run_dir), "--allow-smoke"]) == 0
    assert "SMOKE TEST" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# the reviewer API does not ask
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def client(smoke_run: Path, pilot_run: Path) -> Any:
    import shutil

    from fastapi.testclient import TestClient

    from chestxpg.validation import DEFAULT_TEMPLATE_MANIFEST
    from chestxpg.webapi import Settings, create_app

    runs = smoke_run.parent.parent / "runs"
    if not runs.exists():
        runs.mkdir()
        shutil.copytree(smoke_run, runs / smoke_run.name)
        shutil.copytree(pilot_run, runs / pilot_run.name)
    settings = Settings(
        code_version="test",
        runs_dir=runs,
        graphs_dir=REPO_ROOT / DEFAULT_REGISTRY_DIR,
        vocabulary_path=SPEC_VOCAB_PATH,
        template_manifest_path=REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST,
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_the_run_list_shows_a_smoke_run_without_measures(client: Any) -> None:
    runs = {r["run"]: r for r in client.get("/api/v1/runs").json()["runs"]}

    smoke = runs["smoke-run"]
    assert smoke["split"] == "SMOKE"
    assert "smoke" in smoke["error"]
    assert runs["pilot-run"]["error"] is None


def test_a_smoke_run_s_summary_is_refused(client: Any) -> None:
    response = client.get("/api/v1/runs/smoke-run")

    assert response.status_code == 409
    assert "smoke" in response.json()["detail"]


def test_a_smoke_run_s_studies_can_still_be_read(client: Any) -> None:
    response = client.get("/api/v1/runs/smoke-run/studies")

    assert response.status_code == 200
    assert {s["study_hash"] for s in response.json()["studies"]} == set(HASHES)


def test_the_split_is_documented_with_its_rule() -> None:
    assert "smoke" in (Split.__doc__ or "").lower()
    assert BACKEND_KIND != SMOKE_TEST
