"""Builders for state-rule tests. Region and concept IDs come from the fixture vocabulary
`tests/fixtures/vocab/valid_minimal.yaml`."""

from typing import Any

import pytest

from chestxpg.enums import Arm, Assertion, RegionStatus, Side, Split, Zone
from chestxpg.state import EvidenceEntry, ParsedAnswer, RegionState, State
from chestxpg.vocab import QuestionSet, Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR

VOCAB_PATH = FIXTURES_DIR / "vocab" / "valid_minimal.yaml"
REGIONS = ["region_right", "region_left", "region_mixed", "region_none"]


@pytest.fixture(scope="session")
def vocab() -> Vocabulary:
    return load_vocabulary(VOCAB_PATH)


def qsets(vocab: Vocabulary, *regions: str) -> list[QuestionSet]:
    return [vocab.question_set(r) for r in regions]


def make_state(
    regions: dict[str, RegionState] | None = None, evidence: list[EvidenceEntry] | None = None
) -> State:
    return State(
        study_id="study-hash",
        split=Split.DEV,
        arm=Arm.D,
        graph_id="g",
        vocabulary_version="v",
        regions=regions
        if regions is not None
        else {r: RegionState(status=RegionStatus.PENDING) for r in REGIONS},
        evidence=evidence or [],
    )


def entry(entry_id: str, concept: str, assertion: Assertion, **overrides: Any) -> EvidenceEntry:
    fields: dict[str, Any] = {
        "entry_id": entry_id,
        "concept": concept,
        "assertion": assertion,
        "side": Side.RIGHT,
        "zone": Zone.NA,
        "severity": "n/a",
        "region": "region_right",
        "source_node": "assess_right",
        "input": "full",
        "call_id": f"call-{entry_id}",
    }
    fields.update(overrides)
    return EvidenceEntry(**fields)


def answer(region: str, concept: str, assertion: Assertion, **overrides: Any) -> ParsedAnswer:
    fields: dict[str, Any] = {
        "region": region,
        "concept": concept,
        "assertion": assertion,
        "side": Side.RIGHT,
        "zone": Zone.NA,
        "severity": "n/a",
    }
    fields.update(overrides)
    return ParsedAnswer(**fields)


def snapshot(state: State) -> dict[str, Any]:
    return state.model_dump(mode="json")
