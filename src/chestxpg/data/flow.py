"""The inclusion-flow table (spec v0.7 §8.2 "Report counts removed at each step"; decision 0014).

Starting count minus removals equals the final count; `check` asserts that against the count
in the manifests.
"""

from dataclasses import dataclass

from chestxpg.data.errors import DataIntegrityError


@dataclass(frozen=True)
class FlowRow:
    step: str
    reason: str
    removed: int
    remaining: int


class InclusionFlow:
    def __init__(self, start: int, reason: str) -> None:
        self.start = start
        self.rows = [FlowRow("start", reason, 0, start)]

    @property
    def final(self) -> int:
        return self.rows[-1].remaining

    def remove(self, step: str, reason: str, removed: int) -> None:
        """Record a step, even if it removed nothing."""
        if step in {row.step for row in self.rows}:
            raise DataIntegrityError(f"inclusion flow: step {step!r} recorded twice")
        if not 0 <= removed <= self.final:
            raise DataIntegrityError(
                f"inclusion flow: step {step!r} removes {removed} of {self.final}"
            )
        self.rows.append(FlowRow(step, reason, removed, self.final - removed))

    def check(self, final_count: int) -> None:
        """Raise unless start - removals == the table's final == `final_count`."""
        removals = sum(row.removed for row in self.rows)
        if not self.start - removals == self.final == final_count:
            raise DataIntegrityError(
                f"inclusion flow: {self.start} - {removals} != {self.final} or {final_count}"
            )
