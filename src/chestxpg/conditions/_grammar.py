"""The draft predicate set: every function, field, operator and limit the language accepts.

Spec §3.3 lists comparisons, any/all/count over evidence entries, region status and budget
checks; §20 #10 leaves the predicate set open until pre-registration. Everything here is
that draft (decision 0006).
"""

from enum import Enum, StrEnum

from chestxpg.enums import Assertion, RegionStatus, Side, Zone


class Kind(Enum):
    """Value types of the language."""

    BOOL = "bool"
    INT = "int"
    STR = "str"  # free string: severity, source_node
    CONCEPT = "concept"  # active concept ID or OTHER (B9)
    REGION = "region"  # vocabulary region ID
    ASSERTION = "assertion"
    SIDE = "side"
    ZONE = "zone"
    REGION_STATUS = "region_status"


# Enum-valued kinds and the enum their literals must belong to.
ENUM_KINDS: dict[Kind, type[StrEnum]] = {
    Kind.ASSERTION: Assertion,
    Kind.SIDE: Side,
    Kind.ZONE: Zone,
    Kind.REGION_STATUS: RegionStatus,
}

# Kinds whose literals are strings; INT is the only other literal kind.
STRING_KINDS = frozenset({Kind.STR, Kind.CONCEPT, Kind.REGION, *ENUM_KINDS})

# DRAFT(spec§20#10): readable entry fields. `agreeing_support` = number of support records
# with agrees=true (§4.1 support[], §5.4 V1 "independent source agrees").
ENTRY_FIELDS: dict[str, Kind] = {
    "concept": Kind.CONCEPT,
    "assertion": Kind.ASSERTION,
    "side": Kind.SIDE,
    "zone": Kind.ZONE,
    "severity": Kind.STR,  # free string until D13 approves a scale
    "source_node": Kind.STR,
    "region": Kind.REGION,
    "agreeing_support": Kind.INT,
}

# DRAFT(spec§20#10): quantifiers over state.evidence with the implicit variable `e`, and
# their result kinds. They cannot be nested.
QUANTIFIERS: dict[str, Kind] = {"any": Kind.BOOL, "all": Kind.BOOL, "count": Kind.INT}
ENTRY_VARIABLE = "e"

# DRAFT(spec§20#10): state functions. region_status('<region>') reads
# state.regions[<region>].status; calls_remaining() = graph Budget.max_calls minus
# state.budget.calls_used (the reserve for guaranteed steps is the executor's, §5.2).
REGION_STATUS_FUNCTION = "region_status"
CALLS_REMAINING_FUNCTION = "calls_remaining"
STATE_FUNCTIONS: dict[str, Kind] = {
    REGION_STATUS_FUNCTION: Kind.REGION_STATUS,
    CALLS_REMAINING_FUNCTION: Kind.INT,
}

# DRAFT(spec§20#10): comparison operators. Equality and `in [list]` for every kind;
# ordering for integers only. No `not in`, `is`, chained comparisons or arithmetic.
EQUALITY_OPS = frozenset({"==", "!=", "in"})
ORDER_OPS = frozenset({"<", "<=", ">", ">="})

# Input limits, checked before and after `ast.parse` (pathological input).
MAX_LENGTH = 1000
MAX_DEPTH = 32
