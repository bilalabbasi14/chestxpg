"""Contract tests for the condition-language interface (spec §3.3)."""

import inspect

from chestxpg.conditions import evaluate
from chestxpg.graph import Budget


def test_evaluate_takes_graph_budget_as_keyword_only() -> None:
    """Budget predicates need the call cap, which lives on the graph, not the state."""
    param = inspect.signature(evaluate).parameters["budget"]

    assert param.kind is inspect.Parameter.KEYWORD_ONLY
    assert param.annotation is Budget
    assert param.default is inspect.Parameter.empty
