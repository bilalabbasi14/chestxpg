"""Contract tests for executor enums (spec §4.2, §5.2)."""

from typing import Any

import pytest
from pydantic import ValidationError

from chestxpg.enums import Arm, Split
from chestxpg.executor import FailureCode, Outcome, StudyInput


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
        "unsupported_negative",  # §5.5
        "contradiction_unresolved",  # §5.5, decision 0010
        "template_check_failed",  # §5.2, §5.5 (spec v0.7.1 CC-1)
    }


def _study(**overrides: Any) -> StudyInput:
    fields: dict[str, Any] = {
        "study_id": "study-hash",
        "split": Split.PILOT,
        "arm": Arm.D,
        "image_ref": "image-hash",
    }
    fields.update(overrides)
    return StudyInput(**fields)


def test_study_input_arm_f_requires_run() -> None:
    with pytest.raises(ValidationError):
        _study(arm=Arm.F)

    assert _study(arm=Arm.F, run=3).run == 3


@pytest.mark.parametrize("arm", [a for a in Arm if a is not Arm.F])
def test_study_input_run_rejected_for_non_evolved_arm(arm: Arm) -> None:
    with pytest.raises(ValidationError):
        _study(arm=arm, run=1)
