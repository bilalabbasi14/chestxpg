"""Builders for state-rule tests. Region and concept IDs come from the fixture vocabulary
`tests/fixtures/vocab/valid_minimal.yaml`."""

from typing import Any

import pytest

from chestxpg.enums import Arm, Assertion, RegionStatus, Side, Split, Zone
from chestxpg.state import (
    EvidenceEntry,
    ParsedAnswer,
    RecordResult,
    RegionState,
    State,
    record_region_answer,
)
from chestxpg.vocab import QuestionSet, Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR

VOCAB_PATH = FIXTURES_DIR / "vocab" / "valid_minimal.yaml"
REGIONS = ["region_right", "region_left", "region_mixed", "region_none"]

# every pertinent-negative (yes/no) question of the fixture, per region, with the side a
# yes/no answer carries (the region's fixed side, else n/a)
PN_QUESTIONS: dict[str, list[tuple[str, Side]]] = {
    "region_right": [("ALPHA", Side.RIGHT), ("GAMMA", Side.RIGHT)],
    "region_left": [("ALPHA", Side.LEFT), ("GAMMA", Side.LEFT)],
    "region_mixed": [("GAMMA", Side.NA)],
    "region_none": [("EPSILON", Side.NA)],
}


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


def answer(
    region: str, concept: str, assertion: Assertion, side: Side | str, **overrides: Any
) -> ParsedAnswer:
    """A parsed answer; the side is always explicit (it must suit the region or crop)."""
    fields: dict[str, Any] = {
        "region": region,
        "concept": concept,
        "assertion": assertion,
        "side": side,
        "zone": Zone.NA,
        "severity": "n/a",
    }
    fields.update(overrides)
    return ParsedAnswer(**fields)


def record(
    vocab: Vocabulary,
    state: State,
    covers: list[str],
    answers: list[ParsedAnswer],
    call_id: str = "c1",
    crop_side: Side | None = None,
) -> RecordResult:
    return record_region_answer(
        state,
        "node_1",
        covers,
        qsets(vocab, *covers),
        answers,
        call_id,
        input="full",
        vocab=vocab,
        crop_side=crop_side,
    )


def read_all(vocab: Vocabulary, skip: frozenset[tuple[str, str]] = frozenset()) -> State:
    """Every region read; each pertinent-negative question answered absent unless skipped."""
    state = make_state()
    for region, questions in PN_QUESTIONS.items():
        answers = [
            answer(region, concept, Assertion.ABSENT, side, from_yes_no=True)
            for concept, side in questions
            if (region, concept) not in skip
        ]
        state = record(vocab, state, [region], answers, call_id=f"c_{region}").state
    return state


def snapshot(state: State) -> dict[str, Any]:
    return state.model_dump(mode="json")
