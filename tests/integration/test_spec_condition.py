"""The §3.1 example condition, verbatim, against the real draft vocabulary (integrity)."""

import json

import pytest

from chestxpg.conditions import evaluate, parse
from chestxpg.enums import Arm, Assertion, Side, Split, Zone
from chestxpg.graph import Budget
from chestxpg.state import EvidenceEntry, State
from chestxpg.vocab import load_vocabulary
from tests.conftest import FIXTURES_DIR, SPEC_VOCAB_PATH

pytestmark = pytest.mark.integrity

# The verbatim §3.1 graph (an integrity test elsewhere compares it with the spec).
SPEC_GRAPH = FIXTURES_DIR / "graphs" / "valid" / "spec_3_1_example.json"


def _spec_condition() -> str:
    graph = json.loads(SPEC_GRAPH.read_text(encoding="utf-8"))
    condition: str = graph["edges"][0]["condition"]
    return condition


def _state(concept: str, side: Side, assertion: Assertion) -> State:
    entry = EvidenceEntry(
        entry_id="e1",
        concept=concept,
        assertion=assertion,
        side=side,
        zone=Zone.NA,
        severity="n/a",
        region="pleura",
        source_node="assess_pleura",
        input="full",
        call_id="c1",
    )
    return State(
        study_id="s",
        split=Split.DEV,
        arm=Arm.D,
        graph_id="g",
        vocabulary_version="v",
        evidence=[entry],
    )


def test_spec_example_condition_parses_unchanged() -> None:
    text = _spec_condition()
    condition = parse(text, load_vocabulary(SPEC_VOCAB_PATH))

    assert condition.source == text


@pytest.mark.parametrize(
    ("concept", "side", "assertion", "expected"),
    [
        ("PLEURAL_EFFUSION", Side.LEFT, Assertion.INDETERMINATE, True),
        ("PLEURAL_EFFUSION", Side.BILATERAL, Assertion.INDETERMINATE, True),
        ("PLEURAL_EFFUSION", Side.RIGHT, Assertion.INDETERMINATE, False),
        ("PLEURAL_EFFUSION", Side.LEFT, Assertion.PRESENT_DEFINITE, False),
        ("PNEUMOTHORAX", Side.LEFT, Assertion.INDETERMINATE, False),
    ],
)
def test_spec_example_condition_evaluates(
    concept: str, side: Side, assertion: Assertion, expected: bool
) -> None:
    condition = parse(_spec_condition(), load_vocabulary(SPEC_VOCAB_PATH))
    budget = Budget(max_calls="<set from P0>", reserved_for_guaranteed="<computed>")

    assert evaluate(condition, _state(concept, side, assertion), budget=budget) is expected
