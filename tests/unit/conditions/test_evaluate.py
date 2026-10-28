"""Evaluating conditions against a State and the graph Budget (spec §3.3, §4.3; decision 0006)."""

import pytest

from chestxpg.conditions import Condition, ConditionError, evaluate, parse
from chestxpg.enums import Assertion, RegionStatus, Side, Zone
from chestxpg.state import Support, SupportSource
from chestxpg.vocab import Vocabulary
from tests.unit.conditions.conftest import EXAMPLE, budget, entry, make_state

A = Assertion


def _eval(vocab: Vocabulary, text: str, state, max_calls: int | str = 10) -> bool:
    return evaluate(parse(text, vocab), state, budget=budget(max_calls))


# ---------------------------------------------------------------------------
# the §3.1 example shape
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("evidence", "expected"),
    [
        ([entry()], True),
        ([entry(side=Side.BILATERAL)], True),
        ([entry(side=Side.RIGHT)], False),
        ([entry(assertion=A.PRESENT_DEFINITE)], False),
        ([entry("GAMMA")], False),
        ([], False),
        ([entry("GAMMA"), entry(side=Side.RIGHT), entry(entry_id="e9")], True),
    ],
)
def test_example_condition(vocab: Vocabulary, evidence, expected: bool) -> None:
    assert _eval(vocab, EXAMPLE, make_state(evidence)) is expected


# ---------------------------------------------------------------------------
# quantifiers
# ---------------------------------------------------------------------------


def test_any_and_all_on_empty_evidence(vocab: Vocabulary) -> None:
    empty = make_state([])

    assert _eval(vocab, "any(e.concept == 'ALPHA')", empty) is False
    assert _eval(vocab, "all(e.concept == 'ALPHA')", empty) is True
    assert _eval(vocab, "count(e.concept == 'ALPHA') == 0", empty) is True


def test_all_requires_every_entry(vocab: Vocabulary) -> None:
    mixed = make_state([entry(), entry("GAMMA")])

    assert _eval(vocab, "all(e.concept == 'ALPHA')", mixed) is False
    assert _eval(vocab, "all(e.concept in ['ALPHA', 'GAMMA'])", mixed) is True


@pytest.mark.parametrize(
    ("op", "n", "expected"),
    [
        ("==", 1, False), ("==", 2, True), ("==", 3, False),
        ("!=", 2, False), ("!=", 3, True),
        ("<", 2, False), ("<", 3, True),
        ("<=", 1, False), ("<=", 2, True),
        (">", 1, True), (">", 2, False),
        (">=", 2, True), (">=", 3, False),
    ],
)  # fmt: skip
def test_count_boundaries(vocab: Vocabulary, op: str, n: int, expected: bool) -> None:
    state = make_state([entry(), entry(entry_id="e2"), entry("GAMMA", entry_id="e3")])

    assert _eval(vocab, f"count(e.concept == 'ALPHA') {op} {n}", state) is expected


def test_count_in_list(vocab: Vocabulary) -> None:
    state = make_state([entry(), entry(entry_id="e2")])

    assert _eval(vocab, "count(e.concept == 'ALPHA') in [2, 4]", state) is True
    assert _eval(vocab, "count(e.concept == 'ALPHA') in [1, 3]", state) is False


# ---------------------------------------------------------------------------
# operators and fields
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("any(e.side != 'left')", False),
        ("any(not (e.side == 'left'))", False),
        ("not any(e.side == 'right')", True),
        ("any(e.side == 'right' or e.zone == 'upper')", True),
        ("any(e.side == 'right') or any(e.zone == 'upper')", True),
        ("any(e.side == 'left' and (e.zone == 'lower' or e.zone == 'upper'))", True),
        ("any(e.zone == 'n/a')", False),
        ("any(e.severity == 'n/a')", True),
        ("any(e.source_node == 'assess_left')", True),
        ("any(e.region == 'region_left')", True),
        ("any(e.region in ['region_right', 'region_mixed'])", False),
        ("any(e.assertion in ['present_definite', 'present_probable'])", False),
    ],
)
def test_operators_and_fields(vocab: Vocabulary, text: str, expected: bool) -> None:
    state = make_state([entry(zone=Zone.UPPER)])

    assert _eval(vocab, text, state) is expected


def test_agreeing_support_counts_only_agreeing_records(vocab: Vocabulary) -> None:
    support = [
        Support(source=SupportSource.VLM_CROP, agrees=True),
        Support(source=SupportSource.CLASSIFIER, agrees=False),
        Support(source=SupportSource.PROBE, agrees=True),
    ]
    state = make_state([entry(support=support)])

    assert _eval(vocab, "any(e.agreeing_support == 2)", state) is True
    assert _eval(vocab, "any(e.agreeing_support >= 3)", state) is False
    assert _eval(vocab, "all(e.agreeing_support == 0)", make_state([entry()])) is True


@pytest.mark.xfail(strict=True, reason="B2.9: support cannot be neutral yet")
def test_agreeing_support_does_not_count_neutral_records(vocab: Vocabulary) -> None:
    """V7-12: a neutral classifier reading counts neither as agreement nor as disagreement."""
    support = [
        Support(source=SupportSource.VLM_CROP, agrees=True),
        Support(source=SupportSource.CLASSIFIER, agrees=None),
    ]
    state = make_state([entry(support=support)])

    assert _eval(vocab, "any(e.agreeing_support == 1)", state) is True


def test_other_entries_match_by_concept(vocab: Vocabulary) -> None:
    other = entry("OTHER", other_text="small", assertion=A.PRESENT_PROBABLE)

    assert _eval(vocab, "any(e.concept == 'OTHER')", make_state([other])) is True


# ---------------------------------------------------------------------------
# region status
# ---------------------------------------------------------------------------


def test_region_status(vocab: Vocabulary) -> None:
    state = make_state(
        regions={"region_left": RegionStatus.NOT_ASSESSED, "region_right": RegionStatus.ASSESSED}
    )

    assert _eval(vocab, "region_status('region_left') == 'not_assessed'", state) is True
    assert _eval(vocab, "region_status('region_right') == 'not_assessed'", state) is False
    assert _eval(vocab, "region_status('region_right') != 'pending'", state) is True
    assert _eval(vocab, "region_status('region_right') in ['assessed', 'pending']", state) is True


def test_region_missing_from_state_raises_never_guesses(vocab: Vocabulary) -> None:
    condition = parse("region_status('region_mixed') == 'pending'", vocab)

    with pytest.raises(ConditionError) as exc:
        evaluate(condition, make_state(regions={}), budget=budget())
    assert exc.value.code == "region_not_in_state"


# ---------------------------------------------------------------------------
# budget
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("calls_remaining() == 3", True),
        ("calls_remaining() >= 3", True),
        ("calls_remaining() > 3", False),
        ("calls_remaining() < 4", True),
        ("calls_remaining() <= 2", False),
    ],
)
def test_calls_remaining_is_cap_minus_calls_used(
    vocab: Vocabulary, text: str, expected: bool
) -> None:
    assert _eval(vocab, text, make_state(calls_used=7), max_calls=10) is expected


def test_unresolved_budget_placeholder_raises(vocab: Vocabulary) -> None:
    condition = parse("calls_remaining() >= 1", vocab)

    with pytest.raises(ConditionError) as exc:
        evaluate(condition, make_state(), budget=budget("<set from P0>"))
    assert exc.value.code == "budget_unresolved"


def test_placeholder_is_irrelevant_when_budget_is_not_read(vocab: Vocabulary) -> None:
    assert _eval(vocab, EXAMPLE, make_state([entry()]), max_calls="<set from P0>") is True


# ---------------------------------------------------------------------------
# determinism, purity, provenance of the condition
# ---------------------------------------------------------------------------


def test_evaluate_is_deterministic_and_leaves_state_unchanged(vocab: Vocabulary) -> None:
    state = make_state(
        [entry(), entry("GAMMA", entry_id="e2")],
        regions={"region_left": RegionStatus.ASSESSED},
        calls_used=3,
    )
    before = state.model_dump(mode="json")
    condition = parse(f"{EXAMPLE} and region_status('region_left') == 'assessed'", vocab)
    b = budget(10)

    first = evaluate(condition, state, budget=b)
    second = evaluate(condition, state, budget=b)

    assert first is second is True
    assert state.model_dump(mode="json") == before
    assert b.max_calls == 10


def test_condition_not_built_by_parse_is_rejected(vocab: Vocabulary) -> None:
    with pytest.raises(ConditionError) as exc:
        evaluate(Condition(source=EXAMPLE), make_state([entry()]), budget=budget())
    assert exc.value.code == "not_parsed"
