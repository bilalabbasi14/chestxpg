"""Per-study fingerprints of a run log, for the determinism check (spec v0.7 §6 step 3;
decision 0018): a study's final report, its evidence and its calls, each by hash. What a rerun
cannot reproduce (when a record was logged, how long a call took) is left out."""

from collections.abc import Sequence
from pathlib import Path

from chestxpg.enums import Assertion, Side
from chestxpg.state import Report, ReportSentence, SentenceKind, State
from chestxpg.tracing import (
    CallRecord,
    JsonlTracer,
    identical_studies,
    load_run,
    study_fingerprints,
)
from tests.unit.executor.runners.conftest import entry
from tests.unit.tracing.conftest import (
    bare_state,
    call,
    counting_clock,
    manifest,
    study,
    study_hash,
)


def _state(name: str, report: str = "No air leak.", side: Side = Side.RIGHT) -> State:
    state = bare_state(name)
    state.evidence = [entry("e1", "AIR_LEAK", Assertion.PRESENT_DEFINITE, "lung_right", side)]
    state.report = Report(
        text=report,
        version=1,
        sentences=[ReportSentence(text=report, entry_ids=["e1"], kind=SentenceKind.FINDING)],
    )
    state.report_versions = [state.report]
    return state


def _run(path: Path, states: Sequence[State], calls: Sequence[CallRecord]) -> Path:
    with JsonlTracer(path, manifest=manifest(), clock=counting_clock()) as tracer:
        for record in calls:
            tracer.log_call(record)
        for state in states:
            tracer.log_study(study(state))
    return path


def test_a_rerun_with_other_timings_has_the_same_fingerprints(tmp_path: Path) -> None:
    first = _run(tmp_path / "a", [_state("s1"), _state("s2")], [call("s1"), call("s2")])
    second = _run(
        tmp_path / "b",
        [_state("s1"), _state("s2")],
        [call("s1", latency_s=9.0, gpu_seconds=8.0), call("s2", latency_s=0.5)],
    )

    assert study_fingerprints(load_run(first)) == study_fingerprints(load_run(second))


def test_a_changed_report_evidence_or_call_changes_that_study_s_fingerprint(
    tmp_path: Path,
) -> None:
    base = study_fingerprints(load_run(_run(tmp_path / "a", [_state("s1")], [call("s1")])))
    changed = {
        "report": _run(tmp_path / "r", [_state("s1", report="No big heart.")], [call("s1")]),
        "evidence": _run(tmp_path / "e", [_state("s1", side=Side.LEFT)], [call("s1")]),
        "calls": _run(tmp_path / "c", [_state("s1")], [call("s1", raw_output="{}")]),
    }
    key = study_hash("s1")

    for part, path in changed.items():
        other = study_fingerprints(load_run(path))[key]
        differs = {
            name
            for name in ("report", "evidence", "calls")
            if getattr(other, name) != getattr(base[key], name)
        }
        assert differs == {part}, part


def test_the_share_counts_studies_identical_in_all_three(tmp_path: Path) -> None:
    first = _run(tmp_path / "a", [_state("s1"), _state("s2")], [call("s1"), call("s2")])
    second = _run(
        tmp_path / "b",
        [_state("s1"), _state("s2", report="No big heart.")],
        [call("s1"), call("s2")],
    )
    earlier, later = study_fingerprints(load_run(first)), study_fingerprints(load_run(second))
    hashes = [study_hash("s1"), study_hash("s2"), study_hash("missing")]

    assert identical_studies(earlier, later, hashes) == [study_hash("s1")]
