"""Builders for condition-language tests; IDs come from the fixture `valid_minimal.yaml`."""

from typing import Any

import pytest

from chestxpg.enums import Arm, Assertion, RegionStatus, Side, Split, Zone
from chestxpg.graph import Budget
from chestxpg.state import BudgetUsage, EvidenceEntry, RegionState, State
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR

VOCAB_PATH = FIXTURES_DIR / "vocab" / "valid_minimal.yaml"

# The §3.1 example condition with the fixture's ALPHA in place of PLEURAL_EFFUSION.
EXAMPLE = (
    "any(e.concept=='ALPHA' and e.side in ['left','bilateral'] and e.assertion=='indeterminate')"
)


@pytest.fixture(scope="session")
def vocab() -> Vocabulary:
    return load_vocabulary(VOCAB_PATH)


def entry(concept: str = "ALPHA", **overrides: Any) -> EvidenceEntry:
    fields: dict[str, Any] = {
        "entry_id": "e1",
        "concept": concept,
        "assertion": Assertion.INDETERMINATE,
        "side": Side.LEFT,
        "zone": Zone.NA,
        "severity": "n/a",
        "region": "region_left",
        "source_node": "assess_left",
        "input": "full",
        "call_id": "c1",
    }
    fields.update(overrides)
    return EvidenceEntry(**fields)


def make_state(
    evidence: list[EvidenceEntry] | None = None,
    regions: dict[str, RegionStatus] | None = None,
    calls_used: int = 0,
) -> State:
    return State(
        study_id="study-hash",
        split=Split.DEV,
        arm=Arm.D,
        graph_id="g",
        vocabulary_version="v",
        regions={r: RegionState(status=s) for r, s in (regions or {}).items()},
        evidence=evidence or [],
        budget=BudgetUsage(calls_used=calls_used),
    )


def budget(max_calls: int | str = 10) -> Budget:
    return Budget(max_calls=max_calls, reserved_for_guaranteed=0)
