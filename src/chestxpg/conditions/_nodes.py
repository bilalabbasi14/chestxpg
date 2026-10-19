"""The language's own expression tree. `evaluate` interprets only these nodes.

Literals are already checked and converted: enum fields hold enum members, integers are
non-negative ints.
"""

from dataclasses import dataclass
from enum import StrEnum

Literal = str | int | StrEnum


@dataclass(frozen=True, slots=True)
class EntryField:
    """`e.<name>` inside a quantifier."""

    name: str


@dataclass(frozen=True, slots=True)
class Quantifier:
    """`any(body)`, `all(body)` or `count(body)` over state.evidence."""

    name: str
    body: "Node"


@dataclass(frozen=True, slots=True)
class RegionStatusOf:
    """`region_status('<region>')`."""

    region: str


@dataclass(frozen=True, slots=True)
class CallsRemaining:
    """`calls_remaining()`."""


Operand = EntryField | Quantifier | RegionStatusOf | CallsRemaining


@dataclass(frozen=True, slots=True)
class Compare:
    """`<operand> <op> <literal>`, or `<operand> in [<literals>]`."""

    left: Operand
    op: str
    right: tuple[Literal, ...]  # one value, or the list for `in`


@dataclass(frozen=True, slots=True)
class And:
    items: tuple["Node", ...]


@dataclass(frozen=True, slots=True)
class Or:
    items: tuple["Node", ...]


@dataclass(frozen=True, slots=True)
class Not:
    item: "Node"


Node = Compare | And | Or | Not | Quantifier
