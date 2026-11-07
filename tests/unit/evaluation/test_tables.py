"""The labeler's tables, read from the vocabulary's `evaluator_mappings.chexbert` block (spec v0.7
§7.5, §7.2, §8.3; D5-D8, D11; hard rule 1): all labels, gate labels, the assertion rules, the
label families, the inverse map and the strata labels. Nothing is hard-coded, so every check
here is on the fixture's synthetic labels."""

from typing import Any

import pytest

from chestxpg.evaluation import GATE_RULE, EvaluationError, LabelTables, LabelValue
from tests.unit.evaluation.conftest import label, labels, vocabulary_with

POSITIVE, NEGATIVE, UNCERTAIN, BLANK = (
    LabelValue.POSITIVE,
    LabelValue.NEGATIVE,
    LabelValue.UNCERTAIN,
    LabelValue.BLANK,
)


def test_tables_are_read_in_file_order(tables: LabelTables) -> None:
    assert tables.all_labels == tuple(label(x) for x in "ABCDEFG")
    assert tables.gate_labels == tuple(label(x) for x in "ABCDE")
    assert list(tables.rules) == ["primary", "sensitivity"]
    assert tables.families == {"ab_family": (label("A"), label("B"))}
    assert tables.inverse_map[label("A")] == ("LUNG_SPOT",)
    assert tables.inverse_map[label("E")] == ()
    assert tables.strata_labels == tuple(label(x) for x in "ABCDEF")


def test_assertion_rules_are_the_asserted_values(tables: LabelTables) -> None:
    assert tables.rules["primary"] == frozenset({POSITIVE, UNCERTAIN})
    assert tables.rules["sensitivity"] == frozenset({POSITIVE})
    assert tables.strata_asserted == frozenset({POSITIVE, UNCERTAIN})


def test_the_gate_rule_is_the_primary_rule() -> None:
    """Spec §7.5: the primary rule decides the gate; the sensitivity rule never does."""
    assert GATE_RULE == "primary"


# ---------------------------------------------------------------------------
# a label set must hold exactly the vocabulary's labels
# ---------------------------------------------------------------------------


def test_a_full_label_set_is_accepted_and_text_values_are_read(tables: LabelTables) -> None:
    raw: dict[str, Any] = {name: "blank" for name in tables.all_labels}
    raw[label("C")] = "uncertain"

    checked = tables.check_labels(raw)

    assert checked[label("C")] is UNCERTAIN
    assert checked[label("A")] is BLANK


def test_a_missing_label_is_an_error_naming_it(tables: LabelTables) -> None:
    raw = labels()
    del raw[label("C")]

    with pytest.raises(EvaluationError, match="Label C"):
        tables.check_labels(raw)


def test_an_unknown_label_is_an_error_naming_it(tables: LabelTables) -> None:
    raw: dict[str, Any] = {**labels(), "Label Z": "positive"}

    with pytest.raises(EvaluationError, match="Label Z"):
        tables.check_labels(raw)


def test_an_unknown_value_is_an_error(tables: LabelTables) -> None:
    raw: dict[str, Any] = {**labels(), label("A"): "probable"}

    with pytest.raises(EvaluationError, match="Label A"):
        tables.check_labels(raw)


# ---------------------------------------------------------------------------
# a vocabulary whose tables are unusable is refused
# ---------------------------------------------------------------------------

PRIMARY = {"asserted": ["positive", "uncertain"], "not_asserted": ["negative", "blank"]}


@pytest.mark.parametrize(
    ("chexbert", "message"),
    [
        ({"assertion_rule": None}, "assertion_rule"),
        ({"family_collapse_sensitivity": None}, "family_collapse_sensitivity"),
        ({"strata": None}, "strata"),
        ({"assertion_rule": {"sensitivity": PRIMARY}}, "primary"),
        (
            {"assertion_rule": {"primary": {"asserted": ["positive"], "not_asserted": ["blank"]}}},
            "every value once",
        ),
        (
            {
                "assertion_rule": {
                    "primary": {
                        "asserted": ["positive", "uncertain"],
                        "not_asserted": ["uncertain", "negative", "blank"],
                    }
                }
            },
            "every value once",
        ),
        (
            {
                "assertion_rule": {
                    "primary": {
                        "asserted": ["positive", "probable"],
                        "not_asserted": ["negative", "blank", "uncertain"],
                    }
                }
            },
            "probable",
        ),
        ({"family_collapse_sensitivity": {"f": ["Label A", "Label F"]}}, "Label F"),
        ({"family_collapse_sensitivity": {"Label C": ["Label A", "Label B"]}}, "Label C"),
        ({"family_collapse_sensitivity": {"f": []}}, "empty"),
        (
            {"family_collapse_sensitivity": {"f": ["Label A"], "g": ["Label A", "Label B"]}},
            "Label A",
        ),
        (
            {"strata": {"abnormal_if_any_asserted_in_reference": ["Label Z"]}},
            "asserted_means",
        ),
        (
            {
                "strata": {
                    "abnormal_if_any_asserted_in_reference": ["Label Z"],
                    "asserted_means": ["positive"],
                }
            },
            "Label Z",
        ),
        (
            {
                "strata": {
                    "abnormal_if_any_asserted_in_reference": ["Label A"],
                    "asserted_means": ["likely"],
                }
            },
            "likely",
        ),
    ],
)
def test_unusable_tables_are_refused(chexbert: dict[str, Any], message: str) -> None:
    with pytest.raises(EvaluationError, match=message):
        LabelTables.from_vocabulary(vocabulary_with(chexbert))
