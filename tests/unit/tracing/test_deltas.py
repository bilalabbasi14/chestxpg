"""State deltas: every change a step makes, applied back exactly (spec §12.3; decision 0013).
Region and concept IDs come from the validator fixture vocabulary."""

import pytest

from chestxpg.enums import Assertion, FailureCode, Outcome, RegionStatus, Side, Zone
from chestxpg.graph.io import canonical_bytes
from chestxpg.state import (
    Conflict,
    ConflictStatus,
    EvidenceEntry,
    FailureRecord,
    PathStep,
    Quality,
    RegionState,
    Report,
    State,
    StudyNormal,
)
from chestxpg.tracing import StateDelta, TracingError, apply_delta, diff_states
from tests.unit.tracing.conftest import bare_state


def _entry(entry_id: str, assertion: Assertion = Assertion.INDETERMINATE) -> EvidenceEntry:
    return EvidenceEntry(
        entry_id=entry_id,
        concept="PLEURAL_FLUID",
        assertion=assertion,
        side=Side.LEFT,
        zone=Zone.NA,
        severity="n/a",
        region="pleura",
        source_node="assess_pleura",
        input="full",
        call_id=f"call-{entry_id}",
    )


def _state() -> State:
    state = bare_state("s1")
    state.regions = {
        "pleura": RegionState(status=RegionStatus.PENDING),
        "heart": RegionState(status=RegionStatus.PENDING),
    }
    return state


def _then(state: State) -> State:
    return state.model_copy(deep=True)


def _round_trip(before: State, after: State) -> StateDelta:
    delta = diff_states(before, after)
    applied = apply_delta(before, delta)
    assert applied == after
    assert canonical_bytes(applied.model_dump(mode="json")) == canonical_bytes(
        after.model_dump(mode="json")
    )
    assert StateDelta.model_validate_json(delta.model_dump_json()) == delta
    return delta


def _step(state: State, node_id: str = "assess_pleura") -> State:
    new = _then(state)
    new.path = [*state.path, PathStep(step=len(state.path), node_id=node_id, outcome=Outcome.OK)]
    return new


# ---------------------------------------------------------------------------
# each kind of change round-trips
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_no_change_gives_an_empty_delta_with_the_budget_snapshot() -> None:
    state = _state()
    delta = _round_trip(state, _then(state))

    assert delta == StateDelta(budget=state.budget)


@pytest.mark.integrity
def test_evidence_added_changed_and_removed() -> None:
    before = _state()
    before.evidence = [_entry("a"), _entry("b"), _entry("c")]
    after = _then(before)
    after.evidence = [
        _entry("a"),
        _entry("c", Assertion.PRESENT_PROBABLE),
        _entry("d"),
    ]

    delta = _round_trip(before, after)

    assert [e.entry_id for e in delta.evidence_added] == ["d"]
    assert [
        (c.entry_id, c.before.assertion, c.after.assertion) for c in delta.evidence_changed
    ] == [("c", Assertion.INDETERMINATE, Assertion.PRESENT_PROBABLE)]
    assert delta.evidence_removed == ["b"]


@pytest.mark.integrity
def test_conflicts_added_and_updated_by_position() -> None:
    before = _state()
    before.evidence = [_entry("a"), _entry("b")]
    before.conflicts = [
        Conflict(entry_ids=["a", "b"], type="assertion", status=ConflictStatus.OPEN)
    ]
    after = _then(before)
    after.conflicts = [
        Conflict(entry_ids=["a", "b"], type="assertion", status=ConflictStatus.RESOLVED),
        Conflict(entry_ids=["a"], type="llm_flag", status=ConflictStatus.OPEN),
    ]

    delta = _round_trip(before, after)

    assert [(c.index, c.before.status, c.after.status) for c in delta.conflicts_updated] == [
        (0, ConflictStatus.OPEN, ConflictStatus.RESOLVED)
    ]
    assert [c.type for c in delta.conflicts_added] == ["llm_flag"]


@pytest.mark.integrity
def test_failures_added_keep_their_position() -> None:
    """The recovered-rerun system_fail goes first (decision 0007); others are appended."""
    late = FailureRecord(step=3, node_id="assess_pleura", code=FailureCode.PARSE_FAIL)
    before = _state()
    before.failures = [late]
    after = _then(before)
    first = FailureRecord(step=0, node_id=None, code=FailureCode.SYSTEM_FAIL, detail="rerun")
    last = FailureRecord(step=4, node_id="assess_heart", code=FailureCode.CONCEPT_UNMAPPED)
    after.failures = [first, late, last]

    delta = _round_trip(before, after)

    assert [(f.at, f.record.code) for f in delta.failures_added] == [
        (0, FailureCode.SYSTEM_FAIL),
        (2, FailureCode.CONCEPT_UNMAPPED),
    ]


@pytest.mark.integrity
def test_regions_changed_carry_the_full_region_state() -> None:
    before = _state()
    after = _then(before)
    after.regions["pleura"] = RegionState(
        status=RegionStatus.NOT_ASSESSED, n_calls=2, not_assessed_concepts=["PLEURAL_FLUID"]
    )

    delta = _round_trip(before, after)

    (change,) = delta.regions_changed
    assert change.region == "pleura"
    assert change.before is not None and change.after is not None
    assert (change.before.status, change.after.status) == (
        RegionStatus.PENDING,
        RegionStatus.NOT_ASSESSED,
    )
    assert change.after.not_assessed_concepts == ["PLEURAL_FLUID"]


@pytest.mark.integrity
def test_regions_removed_and_added() -> None:
    """A runner may replace the regions (the executor tests' region_not_in_state fault)."""
    before = _state()
    after = _then(before)
    after.regions = {"heart": before.regions["heart"]}
    removed = _round_trip(before, after)
    again = _then(after)
    again.regions["lung_left"] = RegionState(status=RegionStatus.PENDING)
    added = _round_trip(after, again)

    assert [(c.region, c.after) for c in removed.regions_changed] == [("pleura", None)]
    assert [(c.region, c.before) for c in added.regions_changed] == [("lung_left", None)]


@pytest.mark.integrity
def test_path_step_and_budget_snapshot() -> None:
    before = _state()
    after = _step(before)
    after.budget.calls_used = 2
    after.budget.calls_reserved = 5
    after.budget.tokens_in = 30

    delta = _round_trip(before, after)

    assert delta.path_step == after.path[-1]
    assert delta.budget == after.budget


@pytest.mark.integrity
def test_report_versions_quality_and_derived_before_and_after() -> None:
    before = _state()
    before.report = Report(text="v1", version=1)
    before.report_versions = [before.report]
    after = _then(before)
    repaired = Report(text="v1 repaired", version=1)  # a final-check repair replaces it
    after.report = repaired
    after.report_versions = [repaired]
    after.quality = Quality(projection="PA", flags=["pleura"])
    after.derived.study_normal = StudyNormal.UNDETERMINED

    delta = _round_trip(before, after)

    assert delta.report is not None and delta.report.after == repaired
    assert delta.report_versions is not None
    assert delta.report_versions.before == [Report(text="v1", version=1)]
    assert delta.quality is not None and delta.quality.after.flags == ["pleura"]
    assert delta.derived is not None and delta.derived.before.study_normal is None


# ---------------------------------------------------------------------------
# changes a delta cannot express are errors, never dropped
# ---------------------------------------------------------------------------


def _unrepresentable(before: State, after: State) -> None:
    with pytest.raises(TracingError) as exc:
        diff_states(before, after)
    assert exc.value.code == "delta_unrepresentable"


@pytest.mark.integrity
def test_identity_field_change_is_unrepresentable() -> None:
    before = _state()
    after = _then(before)
    after.image_ref = "other-image"

    _unrepresentable(before, after)


@pytest.mark.integrity
def test_reordered_evidence_is_unrepresentable() -> None:
    before = _state()
    before.evidence = [_entry("a"), _entry("b")]
    after = _then(before)
    after.evidence = [_entry("b"), _entry("a")]

    _unrepresentable(before, after)


@pytest.mark.integrity
def test_removed_conflict_is_unrepresentable() -> None:
    before = _state()
    before.evidence = [_entry("a")]
    before.conflicts = [Conflict(entry_ids=["a"], type="llm_flag", status=ConflictStatus.OPEN)]
    after = _then(before)
    after.conflicts = []

    _unrepresentable(before, after)


@pytest.mark.integrity
def test_removed_failure_is_unrepresentable() -> None:
    before = _state()
    before.failures = [FailureRecord(step=0, node_id=None, code=FailureCode.SYSTEM_FAIL)]
    after = _then(before)
    after.failures = []

    _unrepresentable(before, after)


@pytest.mark.integrity
def test_two_path_steps_are_unrepresentable() -> None:
    before = _state()

    _unrepresentable(before, _step(_step(before), "assess_heart"))


@pytest.mark.integrity
def test_reordered_regions_are_unrepresentable() -> None:
    before = _state()
    after = _then(before)
    after.regions = {"heart": before.regions["heart"], "pleura": before.regions["pleura"]}

    _unrepresentable(before, after)


# ---------------------------------------------------------------------------
# applying checks every "before" value
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_applying_to_a_different_state_is_a_replay_mismatch() -> None:
    before = _state()
    before.evidence = [_entry("a")]
    after = _then(before)
    after.evidence = [_entry("a", Assertion.PRESENT_DEFINITE)]
    delta = diff_states(before, after)
    other = _then(before)
    other.evidence = [_entry("a", Assertion.ABSENT)]

    with pytest.raises(TracingError) as exc:
        apply_delta(other, delta)
    assert exc.value.code == "replay_mismatch"


@pytest.mark.integrity
def test_applying_a_path_step_twice_is_a_replay_mismatch() -> None:
    before = _state()
    delta = diff_states(before, _step(before))

    with pytest.raises(TracingError) as exc:
        apply_delta(apply_delta(before, delta), delta)
    assert exc.value.code == "replay_mismatch"


def test_applying_leaves_the_input_unchanged() -> None:
    before = _state()
    after = _step(before)
    after.evidence = [_entry("a")]
    snapshot = _then(before)

    apply_delta(before, diff_states(before, after))

    assert before == snapshot
