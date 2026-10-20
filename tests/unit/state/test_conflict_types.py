"""Advisory conflict types are defined once, in the state module (decisions 0010, 0011)."""

from chestxpg.state import (
    ADVISORY_CONFLICT_TYPES,
    LLM_FLAG,
    UNSIDED_WRITTEN_SEPARATELY,
)


def test_advisory_conflict_types_and_their_wire_values() -> None:
    """These strings are written to run logs; changing them breaks older logs."""
    assert LLM_FLAG == "llm_flag"
    assert UNSIDED_WRITTEN_SEPARATELY == "unsided_written_separately"
    assert frozenset({LLM_FLAG, UNSIDED_WRITTEN_SEPARATELY}) == ADVISORY_CONFLICT_TYPES


def test_certainty_mismatch_is_a_verifier_handled_type() -> None:
    from chestxpg.state import CERTAINTY_MISMATCH

    assert CERTAINTY_MISMATCH == "certainty_mismatch"
    assert CERTAINTY_MISMATCH not in ADVISORY_CONFLICT_TYPES
