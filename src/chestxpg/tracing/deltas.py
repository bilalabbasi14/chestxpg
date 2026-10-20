"""State deltas for per-step trace records (spec §12.3; decision 0013).

`diff_states(before, after)` records every change between two states; `apply_delta`
applies it back, checking each "before" value. Together they must reproduce `after`
exactly, so a change a delta cannot express raises `delta_unrepresentable` instead of being
dropped. A new State field must be added here (or it raises).
"""

from collections.abc import Sequence
from typing import NoReturn

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.state.models import (
    BudgetUsage,
    Conflict,
    Derived,
    EvidenceEntry,
    FailureRecord,
    PathStep,
    Quality,
    RegionState,
    Report,
    State,
)
from chestxpg.tracing.errors import TracingError


class _Delta(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EntryChange(_Delta):
    entry_id: str
    before: EvidenceEntry
    after: EvidenceEntry


class ConflictChange(_Delta):
    """Conflicts have no ID; they are matched by position."""

    index: int = Field(ge=0)
    before: Conflict
    after: Conflict


class FailureAdded(_Delta):
    """`at` is the record's position in the failure list after the step (the recovered-rerun
    `system_fail` is inserted first, decision 0007; every other record is appended)."""

    at: int = Field(ge=0)
    record: FailureRecord


class RegionChange(_Delta):
    """`before` None: the region was added (after the others); `after` None: removed."""

    region: str
    before: RegionState | None
    after: RegionState | None


class ReportChange(_Delta):
    before: Report | None
    after: Report | None


class ReportVersionsChange(_Delta):
    before: list[Report]
    after: list[Report]


class QualityChange(_Delta):
    before: Quality
    after: Quality


class DerivedChange(_Delta):
    before: Derived
    after: Derived


class StateDelta(_Delta):
    """Every change one step made. `budget` is the snapshot after the step (calls used and
    reserved, tokens); the other fields are empty or None when nothing changed."""

    evidence_added: list[EvidenceEntry] = Field(default_factory=list)
    evidence_changed: list[EntryChange] = Field(default_factory=list)
    evidence_removed: list[str] = Field(default_factory=list)
    conflicts_added: list[Conflict] = Field(default_factory=list)
    conflicts_updated: list[ConflictChange] = Field(default_factory=list)
    failures_added: list[FailureAdded] = Field(default_factory=list)
    regions_changed: list[RegionChange] = Field(default_factory=list)
    path_step: PathStep | None = None
    budget: BudgetUsage
    report: ReportChange | None = None
    report_versions: ReportVersionsChange | None = None
    quality: QualityChange | None = None
    derived: DerivedChange | None = None


# State fields a delta carries; every other field must not change within a study.
_DELTA_FIELDS = frozenset(
    {
        "evidence",
        "conflicts",
        "failures",
        "regions",
        "path",
        "budget",
        "report",
        "report_versions",
        "quality",
        "derived",
    }
)


def diff_states(before: State, after: State) -> StateDelta:
    """The changes from `before` to `after`. Raises `TracingError("delta_unrepresentable")`
    for a change a delta cannot express."""
    for name in State.model_fields:
        if name not in _DELTA_FIELDS and getattr(before, name) != getattr(after, name):
            _unrepresentable(f"field {name!r} changed")
    added, changed, removed = _diff_evidence(before.evidence, after.evidence)
    conflicts_added, conflicts_updated = _diff_conflicts(before.conflicts, after.conflicts)
    return StateDelta(
        evidence_added=added,
        evidence_changed=changed,
        evidence_removed=removed,
        conflicts_added=conflicts_added,
        conflicts_updated=conflicts_updated,
        failures_added=_diff_failures(before.failures, after.failures),
        regions_changed=_diff_regions(before.regions, after.regions),
        path_step=_diff_path(before.path, after.path),
        budget=after.budget.model_copy(),
        report=(
            None
            if before.report == after.report
            else ReportChange(before=before.report, after=after.report)
        ),
        report_versions=(
            None
            if before.report_versions == after.report_versions
            else ReportVersionsChange(before=before.report_versions, after=after.report_versions)
        ),
        quality=(
            None
            if before.quality == after.quality
            else QualityChange(before=before.quality, after=after.quality)
        ),
        derived=(
            None
            if before.derived == after.derived
            else DerivedChange(before=before.derived, after=after.derived)
        ),
    )


def apply_delta(state: State, delta: StateDelta) -> State:
    """`state` with `delta` applied (a new State; `state` is unchanged). Raises
    `TracingError("replay_mismatch")` when a "before" value is not what `state` holds."""
    new = state.model_copy(deep=True)
    new.evidence = _apply_evidence(new.evidence, delta)
    new.conflicts = _apply_conflicts(new.conflicts, delta)
    failures = list(new.failures)
    for added in sorted(delta.failures_added, key=lambda f: f.at):
        if added.at > len(failures):
            _mismatch(f"failure position {added.at} beyond {len(failures)} records")
        failures.insert(added.at, added.record)
    new.failures = failures
    regions = dict(new.regions)
    for change in delta.regions_changed:
        if regions.get(change.region) != change.before:
            _mismatch(f"region {change.region!r} is not in its logged before-state")
        if change.after is None:
            del regions[change.region]
        else:
            regions[change.region] = change.after.model_copy(deep=True)
    new.regions = regions
    if delta.path_step is not None:
        if delta.path_step.step != len(new.path):
            _mismatch(f"path step {delta.path_step.step} after {len(new.path)} steps")
        new.path = [*new.path, delta.path_step.model_copy()]
    new.budget = delta.budget.model_copy()
    if delta.report is not None:
        _check(new.report == delta.report.before, "report")
        new.report = _copy(delta.report.after)
    if delta.report_versions is not None:
        _check(new.report_versions == delta.report_versions.before, "report versions")
        new.report_versions = [r.model_copy(deep=True) for r in delta.report_versions.after]
    if delta.quality is not None:
        _check(new.quality == delta.quality.before, "quality")
        new.quality = delta.quality.after.model_copy(deep=True)
    if delta.derived is not None:
        _check(new.derived == delta.derived.before, "derived values")
        new.derived = delta.derived.after.model_copy(deep=True)
    return new


# -- diff ----------------------------------------------------------------------------


def _diff_evidence(
    before: Sequence[EvidenceEntry], after: Sequence[EvidenceEntry]
) -> tuple[list[EvidenceEntry], list[EntryChange], list[str]]:
    """Entries are matched by ID: kept entries stay in order, new ones are appended."""
    old = {e.entry_id: e for e in before}
    new_ids = [e.entry_id for e in after]
    if len(old) != len(before) or len(set(new_ids)) != len(new_ids):
        _unrepresentable("duplicate evidence entry IDs")
    kept = [e for e in after if e.entry_id in old]
    added = [e for e in after if e.entry_id not in old]
    if [*kept, *added] != list(after):
        _unrepresentable("an entry was inserted before an existing one")
    present = {e.entry_id for e in kept}
    removed = [i for i in old if i not in present]
    if [e.entry_id for e in kept] != [i for i in old if i in present]:
        _unrepresentable("evidence entries were reordered")
    changed = [
        EntryChange(entry_id=e.entry_id, before=old[e.entry_id], after=e)
        for e in kept
        if old[e.entry_id] != e
    ]
    return added, changed, removed


def _diff_conflicts(
    before: Sequence[Conflict], after: Sequence[Conflict]
) -> tuple[list[Conflict], list[ConflictChange]]:
    if len(after) < len(before):
        _unrepresentable("conflicts were removed")
    updated = [
        ConflictChange(index=i, before=old, after=new)
        for i, (old, new) in enumerate(zip(before, after, strict=False))
        if old != new
    ]
    return list(after[len(before) :]), updated


def _diff_failures(
    before: Sequence[FailureRecord], after: Sequence[FailureRecord]
) -> list[FailureAdded]:
    """`before` must be a subsequence of `after`; the rest are additions with positions."""
    added: list[FailureAdded] = []
    i = 0
    for at, record in enumerate(after):
        if i < len(before) and before[i] == record:
            i += 1
        else:
            added.append(FailureAdded(at=at, record=record))
    if i != len(before):
        _unrepresentable("failure records were removed or reordered")
    return added


def _diff_regions(
    before: dict[str, RegionState], after: dict[str, RegionState]
) -> list[RegionChange]:
    """Kept regions stay in order, new ones come after them."""
    kept = [r for r in after if r in before]
    added = [r for r in after if r not in before]
    if [*kept, *added] != list(after) or kept != [r for r in before if r in after]:
        _unrepresentable("regions were reordered")
    return [
        *(
            RegionChange(region=r, before=before[r], after=after.get(r))
            for r in before
            if before[r] != after.get(r)
        ),
        *(RegionChange(region=r, before=None, after=after[r]) for r in added),
    ]


def _diff_path(before: Sequence[PathStep], after: Sequence[PathStep]) -> PathStep | None:
    if list(after) == list(before):
        return None
    if len(after) == len(before) + 1 and list(after[: len(before)]) == list(before):
        return after[-1]
    _unrepresentable("the path changed by more than one appended step")


# -- apply ---------------------------------------------------------------------------


def _apply_evidence(entries: list[EvidenceEntry], delta: StateDelta) -> list[EvidenceEntry]:
    by_id = {e.entry_id: e for e in entries}
    for entry_id in delta.evidence_removed:
        if entry_id not in by_id:
            _mismatch(f"removed entry {entry_id!r} is not in the evidence")
        del by_id[entry_id]
    for change in delta.evidence_changed:
        if by_id.get(change.entry_id) != change.before:
            _mismatch(f"entry {change.entry_id!r} is not in its logged before-state")
        by_id[change.entry_id] = change.after
    for entry in delta.evidence_added:
        if entry.entry_id in by_id:
            _mismatch(f"added entry {entry.entry_id!r} is already in the evidence")
        by_id[entry.entry_id] = entry
    return list(by_id.values())


def _apply_conflicts(conflicts: list[Conflict], delta: StateDelta) -> list[Conflict]:
    out = [c.model_copy(deep=True) for c in conflicts]
    for change in delta.conflicts_updated:
        if change.index >= len(out) or out[change.index] != change.before:
            _mismatch(f"conflict {change.index} is not in its logged before-state")
        out[change.index] = change.after.model_copy(deep=True)
    return [*out, *(c.model_copy(deep=True) for c in delta.conflicts_added)]


def _copy(report: Report | None) -> Report | None:
    return None if report is None else report.model_copy(deep=True)


def _check(ok: bool, what: str) -> None:
    if not ok:
        _mismatch(f"{what} not in the logged before-state")


def _mismatch(message: str) -> NoReturn:
    raise TracingError("replay_mismatch", message)


def _unrepresentable(message: str) -> NoReturn:
    raise TracingError("delta_unrepresentable", message)
