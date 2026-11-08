"""Arm A, the single pass (spec v0.7 §9.1, §5.2, §12.3; decision 0016): the VLM writes Findings
from the full image in one free-text call. Its logs have no graph, no vocabulary and no
evidence state: a manifest, one record per call and one per study, in their own files, so that
a graph run's reader never mistakes them for its own."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from chestxpg.arms import (
    ARM_A_TEMPLATE_ID,
    SINGLE_PASS_FILES,
    SinglePassManifest,
    SinglePassStudy,
    SinglePassTracer,
    load_single_pass_run,
    run_single_pass,
)
from chestxpg.backends.scripted import EMPTY, ScriptedFreeTextVLM
from chestxpg.backends.types import DecodingParams
from chestxpg.enums import Arm, FailureCode, Outcome, Split
from chestxpg.tracing import BACKEND_KIND, BackendKind

STUDIES = [SinglePassStudy(study_id=f"{n:064x}", image_ref=f"{n + 10:064x}") for n in (1, 2)]


def _clock() -> Callable[[], str]:
    ticks = iter(range(10_000))
    return lambda: f"2026-11-08T00:00:{next(ticks) % 60:02d}Z"


def _timer() -> Callable[[], float]:
    ticks = iter(range(10_000))
    return lambda: float(next(ticks))


def manifest(**changes: Any) -> SinglePassManifest:
    fields: dict[str, Any] = {
        "run_id": "run-a",
        "arm": Arm.A,
        "split": Split.PILOT,
        "config": {BACKEND_KIND: BackendKind.SCRIPTED.value, "models": {"vlm": {"model_id": "m"}}},
        "code_version": "test",
    }
    return SinglePassManifest(**(fields | changes))


def _run(out: Path, vlm: ScriptedFreeTextVLM, studies: list[SinglePassStudy] = STUDIES) -> Any:
    with SinglePassTracer(out, manifest(), clock=_clock()) as tracer:
        return run_single_pass(studies, vlm, tracer, timer=_timer())


def test_each_study_gets_one_call_and_one_findings_text(tmp_path: Path) -> None:
    vlm = ScriptedFreeTextVLM(["  Heart size is normal.\n", "No pneumothorax."])

    records = _run(tmp_path / "run", vlm)

    assert [r.findings for r in records] == ["Heart size is normal.", "No pneumothorax."]
    assert [r.status for r in records] == [Outcome.OK, Outcome.OK]
    assert [r.study_hash for r in records] == [s.study_id for s in STUDIES]
    (request, _) = vlm.requests
    assert request.template_id == ARM_A_TEMPLATE_ID
    assert request.image_ref == STUDIES[0].image_ref
    assert request.decoding == DecodingParams(temperature=0)  # §9.2


def test_the_free_text_request_has_no_schema_and_no_crop() -> None:
    from chestxpg.backends.types import VLMFreeTextRequest

    assert set(VLMFreeTextRequest.model_fields) == {
        "call_id",
        "template_id",
        "image_ref",
        "decoding",
    }


def test_the_logs_have_no_graph_vocabulary_or_evidence(tmp_path: Path) -> None:
    out = tmp_path / "run"
    _run(out, ScriptedFreeTextVLM(["Clear lungs."]))

    assert sorted(p.name for p in out.iterdir()) == sorted(SINGLE_PASS_FILES.values())
    text = "".join(p.read_text(encoding="utf-8") for p in out.iterdir())
    for absent in ("graph_id", "graph_hash", "vocabulary", "node_id", "evidence", "final_state"):
        assert absent not in text


def test_a_call_record_holds_every_field_the_log_needs(tmp_path: Path) -> None:
    out = tmp_path / "run"
    _run(out, ScriptedFreeTextVLM(["Clear lungs."]))

    call = load_single_pass_run(out).calls[0]

    assert (call.arm, call.split, call.study_hash) == (Arm.A, Split.PILOT, STUDIES[0].study_id)
    assert (call.template_id, call.attempt, call.status) == (ARM_A_TEMPLATE_ID, 1, Outcome.OK)
    assert (call.model_id, call.model_revision) == ("fake-model", "r0")
    assert call.decoding_params == DecodingParams(temperature=0)
    assert call.raw_output == "Clear lungs."
    assert call.parsed_output is None
    assert len(call.input_hash) == 64
    assert (call.tokens_in, call.tokens_out, call.latency_s) == (10, 5, 0.01)


def test_the_study_record_totals_its_calls(tmp_path: Path) -> None:
    out = tmp_path / "run"
    _run(out, ScriptedFreeTextVLM(["Clear lungs."]))

    study = load_single_pass_run(out).studies[0]

    assert (study.totals.calls, study.totals.tokens_in, study.totals.tokens_out) == (1, 10, 5)
    assert study.totals.wall_clock_s == 1.0
    assert study.attempts == 1


def test_a_failed_call_is_rerun_once_and_both_are_logged(tmp_path: Path) -> None:
    """§5.2: a system failure reruns the study once; a recovered study still counts it."""
    out = tmp_path / "run"
    records = _run(out, ScriptedFreeTextVLM([RuntimeError("cuda"), "Clear lungs."]), STUDIES[:1])

    calls = load_single_pass_run(out).calls
    assert [(c.attempt, c.status) for c in calls] == [(1, Outcome.ERROR), (2, Outcome.OK)]
    assert calls[0].raw_output == ""
    (record,) = records
    assert (record.status, record.findings, record.attempts) == (Outcome.OK, "Clear lungs.", 2)
    assert record.failures == [FailureCode.SYSTEM_FAIL]


def test_two_failed_attempts_give_an_empty_findings_text(tmp_path: Path) -> None:
    records = _run(tmp_path / "run", ScriptedFreeTextVLM([RuntimeError("cuda")]), STUDIES[:1])

    (record,) = records
    assert (record.status, record.findings, record.attempts) == (Outcome.ERROR, "", 2)
    assert record.failures == [FailureCode.SYSTEM_FAIL, FailureCode.SYSTEM_FAIL]


def test_an_empty_reply_is_a_refusal_and_is_not_retried(tmp_path: Path) -> None:
    out = tmp_path / "run"
    records = _run(out, ScriptedFreeTextVLM([EMPTY]), STUDIES[:1])

    (record,) = records
    assert (record.status, record.findings, record.attempts) == (Outcome.REFUSED, "", 1)
    assert [c.status for c in load_single_pass_run(out).calls] == [Outcome.REFUSED]


def test_the_manifest_is_written_with_start_and_end_times(tmp_path: Path) -> None:
    out = tmp_path / "run"
    _run(out, ScriptedFreeTextVLM(["x"]))

    loaded = load_single_pass_run(out).manifest

    assert loaded.run_id == "run-a"
    assert loaded.started_at and loaded.ended_at
    assert loaded.config["models"] == {"vlm": {"model_id": "m"}}


def test_the_same_run_gives_the_same_bytes(tmp_path: Path) -> None:
    for name in ("one", "two"):
        _run(tmp_path / name, ScriptedFreeTextVLM(["Clear lungs.", "No effusion."]))

    for file in SINGLE_PASS_FILES.values():
        assert (tmp_path / "one" / file).read_bytes() == (tmp_path / "two" / file).read_bytes()


def test_a_non_empty_directory_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "run"
    out.mkdir()
    (out / "other.txt").write_text("x", encoding="utf-8")

    with pytest.raises(FileExistsError):
        SinglePassTracer(out, manifest())


def test_a_study_id_must_be_a_hash() -> None:
    with pytest.raises(ValueError):
        SinglePassStudy(study_id="70000001", image_ref="0" * 64)


def test_only_graph_less_arms_have_a_single_pass_manifest() -> None:
    with pytest.raises(ValueError, match="arm A"):
        manifest(arm=Arm.D)


def test_the_calls_file_is_json_lines_with_sorted_keys(tmp_path: Path) -> None:
    out = tmp_path / "run"
    _run(out, ScriptedFreeTextVLM(["x"]))

    line = (out / SINGLE_PASS_FILES["call"]).read_text(encoding="utf-8").splitlines()[0]
    assert list(json.loads(line)) == sorted(json.loads(line))
