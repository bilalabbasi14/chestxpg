"""Contract tests for the validation result (spec §3.4)."""

from chestxpg.validation import CheckFailure, CheckId, ValidationResult


def test_check_ids_cover_invariants_and_structural_checks() -> None:
    assert [c.value for c in CheckId] == [
        *(f"I{i}" for i in range(1, 5)),
        *(f"B{i}" for i in range(1, 10)),
    ]


def test_result_lists_failed_checks_by_id() -> None:
    result = ValidationResult(
        failed=[
            CheckFailure(check=CheckId.I1, message="region missing on a path"),
            CheckFailure(check=CheckId.B9, message="inactive concept", location="edge 0"),
        ]
    )

    assert [f.check for f in result.failed] == [CheckId.I1, CheckId.B9]
    assert result.failed[0].location is None
