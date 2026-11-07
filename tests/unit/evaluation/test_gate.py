"""Gate scoring (spec v0.7 §7.5; D5-D8): per study and per gate label, false finding = generated
asserted and reference not, missed finding = the reverse, errors = their sum. Asserted means
positive or uncertain under the primary rule and positive only under the sensitivity rule. The
family variant collapses a label family to one label. Labels outside the gate set never count.

On the fixture vocabulary: gate labels A-E; F and G are outside the gate (as Pneumonia and No
Finding are); A and B form the family `ab_family`."""

import pytest

from chestxpg.evaluation import (
    EvaluationError,
    GateErrorKind,
    LabelTables,
    score_gate,
)
from tests.unit.evaluation.conftest import label, labels

pytestmark = pytest.mark.integrity

FALSE, MISSED = GateErrorKind.FALSE_FINDING, GateErrorKind.MISSED_FINDING


def _errors(tables: LabelTables, generated: str, reference: str, rule: str) -> tuple[int, int]:
    """(false findings, missed findings) for one label, A, with the given values."""
    score = score_gate(labels(A=generated), labels(A=reference), tables, rule=rule)
    return score.false_findings, score.missed_findings


# value pairs (generated, reference) -> (false, missed) under each rule
CASES = [
    # both asserted: agreement, not an error
    ("positive", "positive", (0, 0), (0, 0)),
    ("uncertain", "uncertain", (0, 0), (0, 0)),
    ("positive", "uncertain", (0, 0), (1, 0)),
    ("uncertain", "positive", (0, 0), (0, 1)),
    # generated asserted, reference not: false finding
    ("positive", "negative", (1, 0), (1, 0)),
    ("positive", "blank", (1, 0), (1, 0)),
    ("uncertain", "negative", (1, 0), (0, 0)),
    ("uncertain", "blank", (1, 0), (0, 0)),
    # reference asserted, generated not: missed finding
    ("negative", "positive", (0, 1), (0, 1)),
    ("blank", "positive", (0, 1), (0, 1)),
    ("negative", "uncertain", (0, 1), (0, 0)),
    ("blank", "uncertain", (0, 1), (0, 0)),
    # neither asserted: blank and negative are the same
    ("negative", "negative", (0, 0), (0, 0)),
    ("blank", "blank", (0, 0), (0, 0)),
    ("negative", "blank", (0, 0), (0, 0)),
    ("blank", "negative", (0, 0), (0, 0)),
]


@pytest.mark.parametrize(("generated", "reference", "primary", "sensitivity"), CASES)
def test_every_value_pair_under_both_rules(
    tables: LabelTables,
    generated: str,
    reference: str,
    primary: tuple[int, int],
    sensitivity: tuple[int, int],
) -> None:
    assert _errors(tables, generated, reference, "primary") == primary
    assert _errors(tables, generated, reference, "sensitivity") == sensitivity


def test_the_primary_rule_is_the_default(tables: LabelTables) -> None:
    score = score_gate(labels(A="uncertain"), labels(), tables)

    assert score.rule == "primary"
    assert score.false_findings == 1


def test_errors_are_false_plus_missed_findings_over_the_gate_labels(tables: LabelTables) -> None:
    generated = labels(A="positive", B="uncertain", C="negative", D="positive")
    reference = labels(A="positive", C="positive", D="blank", E="uncertain")

    score = score_gate(generated, reference, tables)

    assert score.false_findings == 2  # B, D
    assert score.missed_findings == 2  # C, E
    assert score.errors == 4
    assert {o.label: o.error for o in score.outcomes} == {
        label("A"): None,
        label("B"): FALSE,
        label("C"): MISSED,
        label("D"): FALSE,
        label("E"): MISSED,
    }


def test_outcomes_follow_the_gate_labels_in_file_order(tables: LabelTables) -> None:
    score = score_gate(labels(), labels(), tables)

    assert tuple(o.label for o in score.outcomes) == tables.gate_labels
    assert score.errors == 0


@pytest.mark.parametrize("letter", ["F", "G"])
def test_labels_outside_the_gate_set_never_count(tables: LabelTables, letter: str) -> None:
    """Pneumonia and No Finding in the real vocabulary (spec §7.5)."""
    disagree = score_gate(labels(**{letter: "positive"}), labels(**{letter: "negative"}), tables)
    reverse = score_gate(labels(**{letter: "blank"}), labels(**{letter: "uncertain"}), tables)

    assert disagree.errors == reverse.errors == 0
    assert label(letter) not in {o.label for o in disagree.outcomes}


def test_an_outcome_records_both_sides_and_the_mapped_concepts(tables: LabelTables) -> None:
    score = score_gate(labels(A="positive"), labels(A="negative"), tables)
    (a,) = [o for o in score.outcomes if o.label == label("A")]

    assert (a.generated_asserted, a.reference_asserted, a.error) == (True, False, FALSE)
    assert a.concepts == ("LUNG_SPOT",)  # the vocabulary's inverse map (spec §7.2)


def test_a_label_without_an_active_concept_maps_to_no_concept(tables: LabelTables) -> None:
    """`Pleural Other` in the real vocabulary: its errors are untraced (spec §7.2)."""
    score = score_gate(labels(E="positive"), labels(), tables)
    (e,) = [o for o in score.outcomes if o.label == label("E")]

    assert e.error is FALSE
    assert e.concepts == ()


def test_an_unknown_rule_is_an_error(tables: LabelTables) -> None:
    with pytest.raises(EvaluationError, match="lenient"):
        score_gate(labels(), labels(), tables, rule="lenient")


# ---------------------------------------------------------------------------
# missing labels
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("side", ["generated", "reference"])
def test_a_missing_gate_label_is_an_error_not_a_blank(tables: LabelTables, side: str) -> None:
    incomplete = labels()
    del incomplete[label("D")]
    pair = (incomplete, labels()) if side == "generated" else (labels(), incomplete)

    with pytest.raises(EvaluationError, match="Label D"):
        score_gate(*pair, tables)


def test_a_missing_label_outside_the_gate_is_an_error_too(tables: LabelTables) -> None:
    """The labeler gives all its labels or the output is not its output."""
    incomplete = labels()
    del incomplete[label("G")]

    with pytest.raises(EvaluationError, match="Label G"):
        score_gate(incomplete, labels(), tables)


# ---------------------------------------------------------------------------
# family collapse (D8)
# ---------------------------------------------------------------------------


def test_a_family_is_one_label_asserted_if_any_member_is(tables: LabelTables) -> None:
    plain = score_gate(labels(A="positive"), labels(B="positive"), tables)
    collapsed = score_gate(
        labels(A="positive"), labels(B="positive"), tables, collapse_families=True
    )

    assert (plain.false_findings, plain.missed_findings) == (1, 1)
    assert collapsed.errors == 0
    assert collapsed.families_collapsed


def test_two_members_asserted_count_once_in_the_family(tables: LabelTables) -> None:
    plain = score_gate(labels(A="positive", B="uncertain"), labels(), tables)
    collapsed = score_gate(
        labels(A="positive", B="uncertain"), labels(), tables, collapse_families=True
    )

    assert plain.false_findings == 2
    assert collapsed.false_findings == 1


def test_a_family_is_missed_only_if_no_member_is_asserted(tables: LabelTables) -> None:
    collapsed = score_gate(
        labels(A="negative"), labels(A="positive", B="positive"), tables, collapse_families=True
    )

    assert collapsed.missed_findings == 1
    assert collapsed.false_findings == 0


def test_labels_outside_a_family_are_scored_as_before(tables: LabelTables) -> None:
    generated = labels(C="positive", D="uncertain")
    reference = labels(E="positive")

    plain = score_gate(generated, reference, tables)
    collapsed = score_gate(generated, reference, tables, collapse_families=True)

    assert (collapsed.false_findings, collapsed.missed_findings) == (2, 1)
    assert (plain.false_findings, plain.missed_findings) == (2, 1)


def test_the_family_label_takes_its_first_member_s_place(tables: LabelTables) -> None:
    collapsed = score_gate(labels(), labels(), tables, collapse_families=True)

    assert tuple(o.label for o in collapsed.outcomes) == (
        "ab_family",
        label("C"),
        label("D"),
        label("E"),
    )


def test_the_family_maps_to_its_members_concepts(tables: LabelTables) -> None:
    collapsed = score_gate(labels(A="positive"), labels(), tables, collapse_families=True)

    assert collapsed.outcomes[0].concepts == ("LUNG_SPOT", "AIR_LEAK")
    assert collapsed.outcomes[0].error is FALSE


def test_the_family_variant_follows_the_rule(tables: LabelTables) -> None:
    """Under the sensitivity rule an uncertain member does not assert the family."""
    generated, reference = labels(A="uncertain"), labels(B="positive")

    primary = score_gate(generated, reference, tables, collapse_families=True)
    sensitivity = score_gate(
        generated, reference, tables, rule="sensitivity", collapse_families=True
    )

    assert primary.errors == 0
    assert (sensitivity.false_findings, sensitivity.missed_findings) == (0, 1)
