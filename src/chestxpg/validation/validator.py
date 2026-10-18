"""Graph validator: invariants I1-I4 and structural checks B1-B9 (spec §3.4)."""

from collections.abc import Set
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from chestxpg.graph.models import Graph
from chestxpg.vocab.vocabulary import Vocabulary


class CheckId(StrEnum):
    I1 = "I1"  # coverage on every START->END path
    I2 = "I2"  # verification before report
    I3 = "I3"  # evidence-only report
    I4 = "I4"  # final check with the minimum checks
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
    location: str | None = None  # node id or edge reference


class ValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    failed: list[CheckFailure]

    @property
    def ok(self) -> bool:
        raise NotImplementedError


def validate(graph: Graph, vocabulary: Vocabulary, template_ids: Set[str]) -> ValidationResult:
    """Run every check; `template_ids` is the template library used by B7."""
    raise NotImplementedError
