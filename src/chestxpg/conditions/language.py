"""Restricted condition language (spec §3.3). No LLM evaluates conditions."""

from pydantic import BaseModel, ConfigDict

from chestxpg.graph.models import Budget
from chestxpg.state.models import State
from chestxpg.vocab.vocabulary import Vocabulary


class Condition(BaseModel):
    """A parsed edge condition. Phase 0 keeps only the source text; the AST comes later."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: str


def parse(text: str, vocabulary: Vocabulary) -> Condition:
    """Parse `text`; concept literals must be IDs in the vocabulary (spec §3.3, B6, B9)."""
    # DRAFT(spec§20#10): the predicate set is open; parse accepts whatever set is fixed at
    # the seed-graph stage.
    raise NotImplementedError


def evaluate(condition: Condition, state: State, *, budget: Budget) -> bool:
    """Evaluate against `state`; budget predicates compare `state.budget` usage with the
    graph's `budget` (call cap and reserve)."""
    # DRAFT(spec§20#10): the budget predicates (names and semantics) are open; they read
    # usage from state.budget and the cap from the graph Budget passed here.
    raise NotImplementedError
