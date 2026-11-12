"""Writing and reading JSONL run logs with a run manifest (spec §12.3, §12.4; decision 0011)."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from chestxpg.graph import NodeType
from chestxpg.tracing import (
    LOG_SCHEMA,
    CallRecord,
    JsonlTracer,
    JsonlWriter,
    RunLogError,
    RunManifest,
    StepTracer,
    TracingError,
    load_run,
)
from tests.fakes.tracer import InMemoryTracer, StepRecordingTracer
from tests.unit.tracing.conftest import (
    GRAPH,
    VOCAB,
    bare_state,
    call,
    counting_clock,
    decision,
    manifest,
    run_files,
    study,
    study_hash,
)


def _write_run(run_dir: Path, clock: Callable[[], str]) -> None:
    with JsonlTracer(run_dir, manifest=manifest(), clock=clock) as tracer:
        tracer.log_call(call("s1"))
        tracer.log_decision(decision("s1", advice_text="Re-examine ≥ 1 region."))
        tracer.log_study(study(bare_state("s1")))


# ---------------------------------------------------------------------------
# round trip and layout
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_each_record_type_round_trips(tmp_path: Path, clock: Callable[[], str]) -> None:
    run_dir = tmp_path / "run"
    records = (call("s1"), decision("s1"), study(bare_state("s1")))
    with JsonlTracer(run_dir, manifest=manifest(), clock=clock) as tracer:
        tracer.log_call(records[0])
        tracer.log_decision(records[1])
        tracer.log_study(records[2])

    run = load_run(run_dir)
    # started_at took tick 00; each record is stamped in order
    assert run.calls == [records[0].model_copy(update={"logged_at": "2026-10-20T00:00:01Z"})]
    assert run.decisions == [records[1].model_copy(update={"logged_at": "2026-10-20T00:00:02Z"})]
    assert run.studies == [records[2].model_copy(update={"logged_at": "2026-10-20T00:00:03Z"})]
    assert run.problems == []


def test_one_file_per_record_type_plus_manifest(tmp_path: Path, clock: Callable[[], str]) -> None:
    _write_run(tmp_path / "run", clock)

    assert sorted(run_files(tmp_path / "run")) == [
        "calls.jsonl",
        "decisions.jsonl",
        "manifest.json",
        "studies.jsonl",
    ]


def test_lines_are_sorted_utf8_lf_json_with_type_and_schema(
    tmp_path: Path, clock: Callable[[], str]
) -> None:
    _write_run(tmp_path / "run", clock)

    for name, record_type in [
        ("calls.jsonl", "call"),
        ("decisions.jsonl", "decision"),
        ("studies.jsonl", "study"),
    ]:
        raw = (tmp_path / "run" / name).read_bytes()
        assert raw.endswith(b"\n") and b"\r" not in raw
        for line in raw.decode("utf-8").splitlines():
            data = json.loads(line)
            assert list(data) == sorted(data)
            assert data["record_type"] == record_type
            assert data["log_schema"] == LOG_SCHEMA
    assert "≥" in (tmp_path / "run" / "decisions.jsonl").read_text(encoding="utf-8")


def test_each_line_is_flushed_before_close(tmp_path: Path, clock: Callable[[], str]) -> None:
    tracer = JsonlTracer(tmp_path / "run", manifest=manifest(), clock=clock)
    tracer.log_call(call("s1"))

    assert (tmp_path / "run" / "calls.jsonl").read_bytes().endswith(b"\n")
    assert len(load_run(tmp_path / "run").calls) == 1
    tracer.close()


# ---------------------------------------------------------------------------
# run directory and manifest
# ---------------------------------------------------------------------------


def test_non_empty_run_dir_is_refused(tmp_path: Path, clock: Callable[[], str]) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "old.txt").write_text("previous run", encoding="utf-8")

    with pytest.raises(TracingError) as exc:
        JsonlTracer(run_dir, manifest=manifest(), clock=clock)
    assert exc.value.code == "run_dir_not_empty"
    assert run_files(run_dir) == {"old.txt": b"previous run"}


def test_existing_empty_run_dir_is_accepted(tmp_path: Path, clock: Callable[[], str]) -> None:
    (tmp_path / "run").mkdir()
    _write_run(tmp_path / "run", clock)

    assert len(load_run(tmp_path / "run").studies) == 1


def test_manifest_is_written_and_read_back(tmp_path: Path, clock: Callable[[], str]) -> None:
    _write_run(tmp_path / "run", clock)
    loaded = load_run(tmp_path / "run").manifest

    expected = manifest().model_copy(
        update={"started_at": "2026-10-20T00:00:00Z", "ended_at": "2026-10-20T00:00:04Z"}
    )
    assert loaded == expected
    assert loaded.graph_id == GRAPH.graph_id
    assert loaded.vocabulary_sha256 == VOCAB.sha256
    assert loaded.code_version == "abc1234"
    assert loaded.node_types["final"] is NodeType.FINAL_CHECK
    assert loaded.node_types["generate"] is NodeType.GENERATE_REPORT


def test_manifest_records_the_report_s_region_order(
    tmp_path: Path, clock: Callable[[], str]
) -> None:
    """Spec v0.7.3 W-1 §2.1: the fixed section order (the vocabulary's coverage list) is
    recorded with the run; a manifest written before it reads back an empty list."""
    _write_run(tmp_path / "run", clock)

    assert load_run(tmp_path / "run").manifest.report_region_order == VOCAB.region_ids()
    older = manifest().model_dump(mode="json")
    del older["report_region_order"]
    assert RunManifest.model_validate(older).report_region_order == []


def test_manifest_has_no_end_time_until_closed(tmp_path: Path, clock: Callable[[], str]) -> None:
    tracer = JsonlTracer(tmp_path / "run", manifest=manifest(), clock=clock)

    assert load_run(tmp_path / "run").manifest.ended_at is None
    tracer.close()
    assert load_run(tmp_path / "run").manifest.ended_at is not None


def test_phase0_constructor_without_manifest_still_logs(
    tmp_path: Path, clock: Callable[[], str]
) -> None:
    """JsonlTracer(out_dir) keeps working; the manifest is derived from the records."""
    with JsonlTracer(tmp_path / "run", clock=clock) as tracer:
        tracer.log_call(call("s1"))
        tracer.log_study(study(bare_state("s1")))

    run = load_run(tmp_path / "run")
    assert (run.manifest.run_id, run.manifest.graph_id) == ("run-1", GRAPH.graph_id)
    assert run.manifest.code_version is None
    assert run.manifest.node_types == {}
    assert len(run.calls) == len(run.studies) == 1


# ---------------------------------------------------------------------------
# hashed study IDs, closed writers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_id", ["study-1", "S" * 64, "ab" * 31, ""])
def test_unhashed_study_id_is_rejected(
    tmp_path: Path, clock: Callable[[], str], bad_id: str
) -> None:
    tracer = JsonlTracer(tmp_path / "run", manifest=manifest(), clock=clock)
    with pytest.raises(TracingError) as exc:
        tracer.log_call(call("s1", study_hash=bad_id))
    assert exc.value.code == "study_id_not_hashed"
    tracer.close()
    assert load_run(tmp_path / "run").calls == []


def test_writing_after_close_is_refused(tmp_path: Path, clock: Callable[[], str]) -> None:
    tracer = JsonlTracer(tmp_path / "run", manifest=manifest(), clock=clock)
    tracer.close()
    tracer.close()  # idempotent

    with pytest.raises(TracingError) as exc:
        tracer.log_call(call("s1"))
    assert exc.value.code == "writer_closed"


def test_jsonl_writer_appends_one_line_per_record(tmp_path: Path) -> None:
    writer = JsonlWriter(tmp_path / "x.jsonl")
    writer.write(call("s1"))
    writer.write(call("s2"))
    writer.close()

    lines = (tmp_path / "x.jsonl").read_text(encoding="utf-8").splitlines()
    assert [CallRecord.model_validate_json(line).study_hash for line in lines] == [
        study_hash("s1"),
        study_hash("s2"),
    ]


# ---------------------------------------------------------------------------
# reading damaged logs
# ---------------------------------------------------------------------------


def test_truncated_last_line_is_reported_and_earlier_lines_load(
    tmp_path: Path, clock: Callable[[], str]
) -> None:
    run_dir = tmp_path / "run"
    with JsonlTracer(run_dir, manifest=manifest(), clock=clock) as tracer:
        tracer.log_call(call("s1"))
        tracer.log_call(call("s2"))
    with (run_dir / "calls.jsonl").open("ab") as f:
        f.write(b'{"record_type": "call", "run_id": "ru')  # a crash mid-line

    run = load_run(run_dir)
    assert [c.study_hash for c in run.calls] == [study_hash("s1"), study_hash("s2")]
    ((problem),) = run.problems
    assert (problem.file, problem.line) == ("calls.jsonl", 3)
    assert "truncated" in problem.message


def test_a_bad_line_before_the_end_is_an_error(tmp_path: Path, clock: Callable[[], str]) -> None:
    run_dir = tmp_path / "run"
    with JsonlTracer(run_dir, manifest=manifest(), clock=clock) as tracer:
        tracer.log_call(call("s1"))
    good = (run_dir / "calls.jsonl").read_bytes()
    (run_dir / "calls.jsonl").write_bytes(b'{"not": "a call"}\n' + good)

    with pytest.raises(RunLogError) as exc:
        load_run(run_dir)
    assert (exc.value.code, exc.value.file, exc.value.line) == ("line_invalid", "calls.jsonl", 1)


def test_record_in_the_wrong_file_is_an_error(tmp_path: Path, clock: Callable[[], str]) -> None:
    run_dir = tmp_path / "run"
    _write_run(run_dir, clock)
    (run_dir / "decisions.jsonl").write_bytes((run_dir / "calls.jsonl").read_bytes())

    with pytest.raises(RunLogError) as exc:
        load_run(run_dir)
    assert exc.value.code == "line_invalid"


def test_missing_manifest_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "run").mkdir()

    with pytest.raises(RunLogError) as exc:
        load_run(tmp_path / "run")
    assert exc.value.code == "manifest_missing"


def test_unsupported_log_schema_is_an_error(tmp_path: Path, clock: Callable[[], str]) -> None:
    run_dir = tmp_path / "run"
    _write_run(run_dir, clock)
    line = json.loads((run_dir / "calls.jsonl").read_text(encoding="utf-8"))
    line["log_schema"] = LOG_SCHEMA + 1
    (run_dir / "calls.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")

    with pytest.raises(RunLogError) as exc:
        load_run(run_dir)
    assert exc.value.code == "schema_unsupported"


# ---------------------------------------------------------------------------
# determinism
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_same_records_and_clock_give_byte_identical_runs(tmp_path: Path) -> None:
    _write_run(tmp_path / "a", counting_clock())
    _write_run(tmp_path / "b", counting_clock())

    assert run_files(tmp_path / "a") == run_files(tmp_path / "b")


def test_step_records_are_an_optional_tracer_method(tmp_path: Path) -> None:
    """Decision 0013: `Tracer` is unchanged; `StepTracer` adds `log_step`."""
    assert isinstance(StepRecordingTracer(), StepTracer)
    assert not isinstance(InMemoryTracer(), StepTracer)  # still a valid Tracer
