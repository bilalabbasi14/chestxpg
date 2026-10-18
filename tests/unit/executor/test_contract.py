"""Contract tests for executor enums (spec §4.2, §5.2)."""

from chestxpg.executor import FailureCode, Outcome


def test_outcome_values_match_node_contract() -> None:
    assert [o.value for o in Outcome] == [
        "ok",
        "parse_fail",
        "refused",
        "budget_exhausted",
        "error",
    ]


def test_failure_codes_match_failure_table() -> None:
    assert {c.value for c in FailureCode} == {
        "parse_fail",
        "concept_unmapped",
        "refused",
        "invalid_choice",
        "guidance_fail",
        "advice_discarded",
        "budget_floor",
        "forced_template",
        "system_fail",
    }
