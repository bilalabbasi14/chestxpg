"""Parse condition text into the language's own tree (spec §3.3, §3.4 B6/B9; decision 0006).

`ast.parse(text, mode="eval")` only builds Python's syntax tree; nothing is executed. The
tree is then walked against a strict whitelist and converted into `_nodes`; any Python node
type not handled below is rejected. Literals are checked against the vocabulary and the
field's enum here, so `evaluate` never sees an unchecked value.
"""

import ast

from chestxpg.conditions import _grammar as g
from chestxpg.conditions import _nodes as n
from chestxpg.conditions.errors import ConditionError
from chestxpg.enums import ConceptStatus
from chestxpg.vocab.vocabulary import Vocabulary

_COMPARE_OPS: dict[type[ast.cmpop], str] = {
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.In: "in",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
}
# Concept statuses a condition may name (B9: active concepts; OTHER is the escape concept).
_NAMEABLE_CONCEPT_STATUSES = frozenset({ConceptStatus.ACTIVE, ConceptStatus.OTHER})


def parse_tree(text: str, vocabulary: Vocabulary) -> n.Node:
    """Parse and check `text`; raise `ConditionError` naming the first problem found."""
    if len(text) > g.MAX_LENGTH:
        raise ConditionError("too_long", f"condition longer than {g.MAX_LENGTH} characters")
    try:
        tree = ast.parse(text, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as e:
        col = getattr(e, "offset", None)
        raise ConditionError("syntax", f"not a valid expression: {e}", col) from None
    if _depth(tree) > g.MAX_DEPTH:
        raise ConditionError("too_deep", f"condition nested deeper than {g.MAX_DEPTH} levels")

    node, kind = _Converter(vocabulary).convert(tree.body, in_quantifier=False)
    if kind is not g.Kind.BOOL or not isinstance(node, n.Node):
        raise _error("type_error", "the condition must be true/false", tree.body)
    return node


def _depth(tree: ast.AST) -> int:
    """Maximum nesting depth, computed without recursion."""
    deepest = 0
    stack = [(tree, 1)]
    while stack:
        node, depth = stack.pop()
        deepest = max(deepest, depth)
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    return deepest


def _error(code: str, message: str, node: ast.AST) -> ConditionError:
    col = getattr(node, "col_offset", None)
    return ConditionError(code, message, None if col is None else col + 1)


class _Converter:
    def __init__(self, vocabulary: Vocabulary) -> None:
        self._vocab = vocabulary
        self._regions = frozenset(vocabulary.region_ids())

    # -- expressions ---------------------------------------------------------------

    def convert(self, node: ast.expr, *, in_quantifier: bool) -> tuple[n.Node | n.Operand, g.Kind]:
        if isinstance(node, ast.BoolOp):
            items = tuple(self._condition(v, in_quantifier=in_quantifier) for v in node.values)
            return (n.And(items) if isinstance(node.op, ast.And) else n.Or(items)), g.Kind.BOOL
        if isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, ast.Not):
                raise _error("unknown_operator", f"operator {_op_name(node.op)} not allowed", node)
            return n.Not(self._condition(node.operand, in_quantifier=in_quantifier)), g.Kind.BOOL
        if isinstance(node, ast.Compare):
            return self._compare(node, in_quantifier=in_quantifier), g.Kind.BOOL
        if isinstance(node, ast.Call):
            return self._call(node, in_quantifier=in_quantifier)
        if isinstance(node, ast.Attribute):
            return self._entry_field(node, in_quantifier=in_quantifier)
        if isinstance(node, ast.Name):
            if node.id == g.ENTRY_VARIABLE:
                raise _error("syntax", "`e` can only be used as e.<field>", node)
            raise _error("unknown_name", f"unknown name {node.id!r}", node)
        if isinstance(node, ast.Constant):
            raise _error("type_error", f"literal {node.value!r} is not a condition", node)
        if isinstance(node, ast.BinOp):
            raise _error("unknown_operator", f"operator {_op_name(node.op)} not allowed", node)
        raise _error("syntax", f"{type(node).__name__} is not allowed in a condition", node)

    def _condition(self, node: ast.expr, *, in_quantifier: bool) -> n.Node:
        converted, kind = self.convert(node, in_quantifier=in_quantifier)
        if kind is not g.Kind.BOOL or not isinstance(converted, n.Node):
            raise _error("type_error", "expected a true/false condition", node)
        return converted

    # -- comparisons ---------------------------------------------------------------

    def _compare(self, node: ast.Compare, *, in_quantifier: bool) -> n.Compare:
        if len(node.ops) != 1:
            raise _error("syntax", "chained comparisons are not allowed", node)
        if isinstance(node.left, ast.Constant | ast.List | ast.Tuple):
            raise _error("syntax", "the left side must be a field or function", node.left)

        left, kind = self.convert(node.left, in_quantifier=in_quantifier)
        if not isinstance(left, n.Operand) or kind is g.Kind.BOOL:
            raise _error("type_error", "the left side must be a value, not a condition", node.left)

        op_type = type(node.ops[0])
        if op_type not in _COMPARE_OPS:
            raise _error("unknown_operator", f"operator {_op_name(node.ops[0])} not allowed", node)
        op = _COMPARE_OPS[op_type]
        if op in g.ORDER_OPS and kind is not g.Kind.INT:
            raise _error("type_error", f"{op!r} compares integers only", node)

        right = node.comparators[0]
        if op == "in":
            if not isinstance(right, ast.List):
                raise _error("syntax", "`in` needs a list literal [...]", right)
            if not right.elts:
                raise _error("syntax", "`in` needs a non-empty list", right)
            values = tuple(self._literal(v, kind) for v in right.elts)
        else:
            values = (self._literal(right, kind),)
        return n.Compare(left, op, values)

    def _literal(self, node: ast.expr, kind: g.Kind) -> n.Literal:
        if isinstance(node, ast.UnaryOp | ast.BinOp):
            raise _error("unknown_operator", f"operator {_op_name(node.op)} not allowed", node)
        if not isinstance(node, ast.Constant):
            raise _error("syntax", "the right side must be a literal", node)
        value = node.value
        if kind is g.Kind.INT:
            if isinstance(value, bool) or not isinstance(value, int):
                raise _error("type_error", f"expected an integer, got {value!r}", node)
            return value
        if not isinstance(value, str):
            raise _error("type_error", f"expected a string for {kind.value}, got {value!r}", node)
        if kind is g.Kind.CONCEPT:
            return self._concept(value, node)
        if kind is g.Kind.REGION:
            return self._region(value, node)
        if kind in g.ENUM_KINDS:
            enum = g.ENUM_KINDS[kind]
            if value not in {m.value for m in enum}:
                raise _error("enum_value_invalid", f"{value!r} is not a valid {kind.value}", node)
            return enum(value)
        return value

    def _concept(self, value: str, node: ast.AST) -> str:
        try:
            status = self._vocab.concept(value).status
        except KeyError:
            raise _error(
                "concept_not_active", f"{value!r} is not a vocabulary concept", node
            ) from None
        if status not in _NAMEABLE_CONCEPT_STATUSES:
            raise _error(
                "concept_not_active", f"{value!r} is {status.value}, not an active concept", node
            )
        return value

    def _region(self, value: str, node: ast.AST) -> str:
        if value not in self._regions:
            raise _error("region_unknown", f"{value!r} is not a vocabulary region", node)
        return value

    # -- calls and fields ----------------------------------------------------------

    def _call(self, node: ast.Call, *, in_quantifier: bool) -> tuple[n.Node | n.Operand, g.Kind]:
        if not isinstance(node.func, ast.Name):
            raise _error("unknown_function", "only named functions can be called", node)
        name = node.func.id
        if name not in g.QUANTIFIERS and name not in g.STATE_FUNCTIONS:
            raise _error("unknown_function", f"unknown function {name!r}", node)
        if node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
            raise _error("bad_arguments", f"{name}() takes positional arguments only", node)

        if name in g.QUANTIFIERS:
            if in_quantifier:
                raise _error("nested_quantifier", f"{name}() inside another quantifier", node)
            if len(node.args) != 1:
                raise _error("bad_arguments", f"{name}() takes exactly one condition", node)
            body = self._condition(node.args[0], in_quantifier=True)
            return n.Quantifier(name, body), g.QUANTIFIERS[name]

        if name == g.REGION_STATUS_FUNCTION:
            if len(node.args) != 1 or not (
                isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
            ):
                raise _error("bad_arguments", f"{name}() takes one region name in quotes", node)
            region = self._region(node.args[0].value, node.args[0])
            return n.RegionStatusOf(region), g.STATE_FUNCTIONS[name]

        if node.args:
            raise _error("bad_arguments", f"{name}() takes no arguments", node)
        return n.CallsRemaining(), g.STATE_FUNCTIONS[name]

    def _entry_field(self, node: ast.Attribute, *, in_quantifier: bool) -> tuple[n.Operand, g.Kind]:
        if not (isinstance(node.value, ast.Name) and node.value.id == g.ENTRY_VARIABLE):
            raise _error("unknown_field", "only e.<field> attribute access is allowed", node)
        if not in_quantifier:
            raise _error("e_outside_quantifier", "`e` is only defined inside any/all/count", node)
        if node.attr not in g.ENTRY_FIELDS:
            raise _error("unknown_field", f"unknown entry field e.{node.attr}", node)
        return n.EntryField(node.attr), g.ENTRY_FIELDS[node.attr]


def _op_name(op: ast.AST) -> str:
    return type(op).__name__
