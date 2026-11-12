"""Validation result types (spec §3.4; decision 0009)."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class CheckId(StrEnum):
    I1 = "I1"  # coverage on every START->END path
    I2 = "I2"  # verification before report
    I3 = "I3"  # evidence-only report
    I4 = "I4"  # final check with the minimum checks, after the report
    B1 = "B1"  # valid JSON; identifiers from fixed vocabularies
    B2 = "B2"  # endpoints exist; reachability
    B3 = "B3"  # optional nodes only after ASSESS_REGION or DECIDE
    B4 = "B4"  # cycles only through optional nodes; revisit bound
    B5 = "B5"  # worst-case path call count <= call cap
    B6 = "B6"  # conditions parse and reference defined state fields
    B7 = "B7"  # template exists for every (covers, input)
    B8 = "B8"  # content linter on edge text
    B9 = "B9"  # active concepts only; vocabulary hash matches


class CheckFailure(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    check: CheckId
    message: str
    location: str | None = None  # "node:<id>", "edge:<source>-><target>", or None (graph)


class SkippedCheck(BaseModel):
    """A check that could not run because a precondition failed (e.g. no unique START)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    check: CheckId
    reason: str


class ValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    failed: list[CheckFailure]
    skipped: list[SkippedCheck] = Field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True only if nothing failed and nothing was skipped (a skip is not a pass)."""
        return not self.failed and not self.skipped


def node_location(node_id: str) -> str:
    return f"node:{node_id}"


def edge_location(source: str, target: str) -> str:
    return f"edge:{source}->{target}"
