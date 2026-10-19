"""Parse-time checks of the condition language (spec §3.3, §3.4 B6/B9; decision 0006)."""

import pytest

from chestxpg.conditions import Condition, ConditionError, parse
from chestxpg.vocab import Vocabulary
from tests.unit.conditions.conftest import EXAMPLE


def _code(text: str, vocab: Vocabulary) -> str:
    with pytest.raises(ConditionError) as exc:
        parse(text, vocab)
    return exc.value.code


# ---------------------------------------------------------------------------
# accepted
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        EXAMPLE,
        "all(e.assertion != 'absent')",
        "count(e.concept == 'GAMMA') >= 2",
        "count(e.side in ['left', 'right']) == 0",
        "any(e.zone == 'upper' or e.zone == 'n/a')",
        "any(not (e.side == 'right'))",
        "not any(e.concept == 'BETA')",
        "any(e.severity == 'n/a') and any(e.source_node == 'assess_left')",
        "any(e.region == 'region_mixed')",
        "any(e.region in ['region_right', 'region_left'])",
        "any(e.agreeing_support >= 1)",
        "region_status('region_none') == 'not_assessed'",
        "region_status('region_mixed') in ['assessed', 'pending']",
        "calls_remaining() >= 2",
        "calls_remaining() in [1, 2]",
        "any(e.concept == 'OTHER')",  # OTHER is allowed (status `other`)
        "(any(e.concept == 'ALPHA') or calls_remaining() > 0) and not all(e.side == 'n/a')",
    ],
)
def test_valid_condition_parses(vocab: Vocabulary, text: str) -> None:
    condition = parse(text, vocab)

    assert isinstance(condition, Condition)
    assert condition.source == text


def test_parse_keeps_source_text_unchanged(vocab: Vocabulary) -> None:
    assert parse(EXAMPLE, vocab).source == EXAMPLE


# ---------------------------------------------------------------------------
# syntax and structure
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("", "syntax"),
        ("any(", "syntax"),
        ("any(e.concept == 'ALPHA'", "syntax"),
        ("e.concept ==", "syntax"),
        ("count(e.side == 'left') == 1 == 1", "syntax"),  # chained comparison
        ("any('ALPHA' == e.concept)", "syntax"),  # literal on the left
        ("any(e.side in [])", "syntax"),  # empty list
        ("any(e.side in ('left', 'right'))", "syntax"),  # tuple, not a list
        ("any(e.concept == e.region)", "syntax"),  # field on the right
        ("e.concept == 'ALPHA'", "e_outside_quantifier"),
        ("any(e)", "syntax"),  # `e` only as e.<field>
        ("any(any(e.concept == 'ALPHA'))", "nested_quantifier"),
        ("any(count(e.concept == 'ALPHA') > 0)", "nested_quantifier"),
        ("any()", "bad_arguments"),
        ("any(e.concept == 'ALPHA', e.side == 'left')", "bad_arguments"),
        ("region_status() == 'assessed'", "bad_arguments"),
        ("region_status(e.region) == 'assessed'", "bad_arguments"),
        ("region_status('region_left', 'x') == 'assessed'", "bad_arguments"),
        ("calls_remaining(1) > 0", "bad_arguments"),
        ("x" * 1001, "too_long"),
        ("not " * 40 + "any(e.concept == 'ALPHA')", "too_deep"),
    ],
)
def test_syntax_and_structure_errors(vocab: Vocabulary, text: str, code: str) -> None:
    assert _code(text, vocab) == code


@pytest.mark.parametrize(
    "text",
    ["exists(e.concept == 'ALPHA')", "len(e) > 0", "max(1, 2) > 0", "region(e) == 'x'"],
)
def test_unknown_function(vocab: Vocabulary, text: str) -> None:
    assert _code(text, vocab) == "unknown_function"


@pytest.mark.parametrize(
    "text",
    [
        "any(e.colour == 'red')",
        "any(e.support == 1)",  # raw support list is not a field; agreeing_support is
        "any(e.call_id == 'c1')",
        "any(e.other_text == 'x')",
        "any(e.entry_id == 'e1')",
    ],
)
def test_unknown_field(vocab: Vocabulary, text: str) -> None:
    assert _code(text, vocab) == "unknown_field"


@pytest.mark.parametrize(
    "text",
    [
        "any(e.concept is 'ALPHA')",
        "any(e.concept not in ['ALPHA'])",
        "count(e.concept == 'ALPHA') + 1 > 2",
        "count(e.concept == 'ALPHA') > -1",
        "any(e.concept == 'ALPHA') ^ any(e.concept == 'GAMMA')",
    ],
)
def test_unknown_operator(vocab: Vocabulary, text: str) -> None:
    assert _code(text, vocab) == "unknown_operator"


# ---------------------------------------------------------------------------
# vocabulary literals (B9) and enum literals
# ---------------------------------------------------------------------------


@pytest.mark.integrity
@pytest.mark.parametrize(
    "text",
    [
        "any(e.concept == 'ZETA')",  # mapping_only
        "any(e.concept == 'ETA')",  # excluded
        "any(e.concept == 'THETA')",  # derived
        "any(e.concept == 'IOTA')",  # candidate
        "any(e.concept == 'NOT_A_CONCEPT')",
        "any(e.concept == 'alpha')",  # IDs are case-sensitive
        "any(e.concept in ['ALPHA', 'ZETA'])",
        "any(e.concept != 'ETA')",
    ],
)
def test_b9_concept_literal_must_be_active(vocab: Vocabulary, text: str) -> None:
    assert _code(text, vocab) == "concept_not_active"


@pytest.mark.parametrize(
    "text",
    [
        "any(e.region == 'region_nowhere')",
        "any(e.region in ['region_left', 'pleura'])",
        "region_status('region_nowhere') == 'assessed'",
    ],
)
def test_region_literal_must_be_a_vocabulary_region(vocab: Vocabulary, text: str) -> None:
    assert _code(text, vocab) == "region_unknown"


@pytest.mark.parametrize(
    "text",
    [
        "any(e.assertion == 'not_queried')",  # internal status, never an entry assertion
        "any(e.assertion == 'present')",
        "any(e.side == 'up')",
        "any(e.side in ['left', 'na'])",
        "any(e.zone == 'posterior')",
        "region_status('region_left') == 'done'",
        "region_status('region_left') == 'queried'",
    ],
)
def test_enum_literal_must_be_valid_for_its_field(vocab: Vocabulary, text: str) -> None:
    assert _code(text, vocab) == "enum_value_invalid"


# ---------------------------------------------------------------------------
# types
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "any(e.side == 3)",
        "any(e.concept == 1)",
        "count(e.concept == 'ALPHA') == 'two'",
        "calls_remaining() == '3'",
        "calls_remaining() >= True",  # bool is not an integer here
        "any(e.agreeing_support == 'x')",
        "any(e.concept < 'ALPHA')",  # ordering only for integers
        "region_status('region_left') > 'pending'",
        "any(e.side in ['left', 3])",  # mixed list
        "any(e.concept)",  # not a predicate
        "count(e.concept == 'ALPHA')",  # an integer, not a condition
        "calls_remaining()",
        "'ALPHA'",
        "3",
        "any(e.concept == 'ALPHA') and 1",
        "any(e.zone == 2.5)",
    ],
)
def test_type_errors(vocab: Vocabulary, text: str) -> None:
    assert _code(text, vocab) == "type_error"


def test_error_names_the_problem(vocab: Vocabulary) -> None:
    with pytest.raises(ConditionError) as exc:
        parse("any(e.concept == 'ZETA')", vocab)

    assert "ZETA" in str(exc.value)
    assert exc.value.code == "concept_not_active"
