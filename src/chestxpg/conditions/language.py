"""Restricted condition language (spec §3.3). No LLM evaluates conditions (§4.3).

Conditions are parsed into the language's own tree (`_parser`) and interpreted
(`_interpreter`); no Python code is ever executed. Grammar and draft predicate set:
`_grammar` and decision 0006.
"""

from pydantic import BaseModel, ConfigDict, PrivateAttr

from chestxpg.conditions import _nodes
from chestxpg.conditions._interpreter import run
from chestxpg.conditions._parser import parse_tree
from chestxpg.conditions.errors import ConditionError
from chestxpg.graph.models import Budget
from chestxpg.state.models import State
from chestxpg.vocab.vocabulary import Vocabulary


class Condition(BaseModel):
    """A parsed edge condition: the source text plus its checked tree.

    Only `parse` sets the tree; a `Condition` built directly cannot be evaluated.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: str
    _tree: _nodes.Node | None = PrivateAttr(default=None)


def parse(text: str, vocabulary: Vocabulary) -> Condition:
    """Parse and check `text` (spec §3.3, B6, B9). Raises `ConditionError` naming the problem:
    unknown function, field, operator or syntax; a concept that is not active (OTHER is
    allowed); a region not in the vocabulary; an invalid enum value; a type error."""
    condition = Condition(source=text)
    condition._tree = parse_tree(text, vocabulary)
    return condition


def evaluate(condition: Condition, state: State, *, budget: Budget) -> bool:
    """Evaluate a parsed condition against `state`; reads, never writes.

    `calls_remaining()` is `budget.max_calls - state.budget.calls_used`. Raises
    `ConditionError`: `not_parsed` (not built by `parse`), `budget_unresolved` (the call
    cap is still a placeholder such as "<set from P0>"), `region_not_in_state`.
    """
    # DRAFT(spec§20#10): the budget predicate is calls_remaining() only; it reads usage
    # from state.budget and the cap from the graph Budget passed here.
    tree = condition._tree
    if tree is None:
        raise ConditionError("not_parsed", "condition was not built by parse()")
    return run(tree, state, budget)
