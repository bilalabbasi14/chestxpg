"""Interpret a parsed condition tree against a State and the graph Budget (spec §3.3, §4.3).

Pure: reads `state` and `budget`, writes nothing, and gives the same result for the same
inputs. `and`/`or` short-circuit left to right, as in the source text.
"""

from collections.abc import Callable

from chestxpg.conditions import _nodes as n
from chestxpg.conditions.errors import ConditionError
from chestxpg.graph.models import Budget
from chestxpg.state.models import EvidenceEntry, State

Value = str | int

# Entry field readers; the keys are exactly `_grammar.ENTRY_FIELDS`.
_ENTRY_FIELDS: dict[str, Callable[[EvidenceEntry], Value]] = {
    "concept": lambda e: e.concept,
    "assertion": lambda e: e.assertion,
    "side": lambda e: e.side,
    "zone": lambda e: e.zone,
    "severity": lambda e: e.severity,
    "source_node": lambda e: e.source_node,
    "region": lambda e: e.region,
    "agreeing_support": lambda e: sum(1 for s in e.support if s.agrees),
}

_ORDER: dict[str, Callable[[int, int], bool]] = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


def run(tree: n.Node, state: State, budget: Budget) -> bool:
    return _Interpreter(state, budget).truth(tree, None)


class _Interpreter:
    def __init__(self, state: State, budget: Budget) -> None:
        self._state = state
        self._budget = budget

    def truth(self, node: n.Node, entry: EvidenceEntry | None) -> bool:
        if isinstance(node, n.Compare):
            return self._compare(node, entry)
        if isinstance(node, n.And):
            return all(self.truth(item, entry) for item in node.items)
        if isinstance(node, n.Or):
            return any(self.truth(item, entry) for item in node.items)
        if isinstance(node, n.Not):
            return not self.truth(node.item, entry)
        if node.name == "any":
            return any(self.truth(node.body, e) for e in self._state.evidence)
        if node.name == "all":
            return all(self.truth(node.body, e) for e in self._state.evidence)
        raise AssertionError(f"not a condition node: {node!r}")  # excluded by the parser

    def _compare(self, node: n.Compare, entry: EvidenceEntry | None) -> bool:
        value = self._value(node.left, entry)
        if node.op == "==":
            return value == node.right[0]
        if node.op == "!=":
            return value != node.right[0]
        if node.op == "in":
            return value in node.right
        right = node.right[0]
        assert isinstance(value, int) and isinstance(right, int)  # parser: integers only
        return _ORDER[node.op](value, right)

    def _value(self, operand: n.Operand, entry: EvidenceEntry | None) -> Value:
        if isinstance(operand, n.EntryField):
            assert entry is not None  # parser: e.<field> only inside a quantifier
            return _ENTRY_FIELDS[operand.name](entry)
        if isinstance(operand, n.Quantifier):  # count(...)
            return sum(1 for e in self._state.evidence if self.truth(operand.body, e))
        if isinstance(operand, n.RegionStatusOf):
            region = self._state.regions.get(operand.region)
            if region is None:
                raise ConditionError(
                    "region_not_in_state",
                    f"region {operand.region!r} is not in the state; its status is not guessed",
                )
            return region.status
        return self._calls_remaining()

    def _calls_remaining(self) -> int:
        cap = self._budget.max_calls
        if not isinstance(cap, int):
            raise ConditionError(
                "budget_unresolved", f"call cap is the unresolved placeholder {cap!r}"
            )
        return cap - self._state.budget.calls_used
