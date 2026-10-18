"""Restricted condition language (spec §3.3). No LLM evaluates conditions."""

from pydantic import BaseModel, ConfigDict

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


def evaluate(condition: Condition, state: State) -> bool:
    # DRAFT(spec§20#10): budget predicates need the call cap, which State does not hold;
    # how they reach it is settled with the predicate set.
    raise NotImplementedError
