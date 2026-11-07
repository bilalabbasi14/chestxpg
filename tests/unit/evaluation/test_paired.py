"""Paired per-study vectors for the gate (spec v0.7 §7.5): d_i = errors_i(candidate) -
errors_i(incumbent) on the same studies, under one rule, in one fixed study order. The
acceptance decision itself (bootstrap bound, margin m, tolerances, ties rejected) is not
built here: it needs m and tau_c (spec §20 #11)."""

import pytest

from chestxpg.evaluation import (
    EvaluationError,
    GateMeasure,
    GateScore,
    LabelTables,
    paired_vector,
    score_gate,
)
from tests.unit.evaluation.conftest import labels, study

pytestmark = pytest.mark.integrity


def _score(
    tables: LabelTables,
    generated: dict[str, str],
    *,
    rule: str = "primary",
    collapse_families: bool = False,
) -> GateScore:
    """A study whose reference asserts A and C."""
    reference = labels(A="positive", C="positive")
    return score_gate(
        labels(**generated), reference, tables, rule=rule, collapse_families=collapse_families
    )


@pytest.fixture
def candidate(tables: LabelTables) -> dict[str, GateScore]:
    return {
        study(3): _score(tables, {"A": "positive", "C": "positive"}),  # 0 errors
        study(1): _score(tables, {"A": "positive", "D": "positive"}),  # false D, missed C: 2
        study(2): _score(tables, {"B": "uncertain"}),  # false B, missed A, C: 3
    }


@pytest.fixture
def incumbent(tables: LabelTables) -> dict[str, GateScore]:
    return {
        study(1): _score(tables, {"A": "positive", "C": "positive", "E": "positive"}),  # 1
        study(2): _score(tables, {"A": "positive"}),  # missed C: 1
        study(3): _score(tables, {"A": "positive", "C": "positive"}),  # 0
    }


def test_differences_are_candidate_minus_incumbent_in_study_hash_order(
    candidate: dict[str, GateScore], incumbent: dict[str, GateScore]
) -> None:
    vector = paired_vector(candidate, incumbent)

    assert vector.study_hashes == (study(1), study(2), study(3))
    assert vector.candidate == (2, 3, 0)
    assert vector.incumbent == (1, 1, 0)
    assert vector.differences == (1, 2, 0)
    assert vector.measure is GateMeasure.ERRORS


def test_the_order_does_not_depend_on_the_input_order(
    candidate: dict[str, GateScore], incumbent: dict[str, GateScore]
) -> None:
    reversed_candidate = dict(reversed(list(candidate.items())))

    assert paired_vector(reversed_candidate, incumbent) == paired_vector(candidate, incumbent)


@pytest.mark.parametrize(
    ("measure", "candidate_values", "incumbent_values", "differences"),
    [
        (GateMeasure.FALSE_FINDINGS, (1, 1, 0), (1, 0, 0), (0, 1, 0)),
        (GateMeasure.MISSED_FINDINGS, (1, 2, 0), (0, 1, 0), (1, 1, 0)),
    ],
)
def test_the_guard_categories_are_paired_the_same_way(
    candidate: dict[str, GateScore],
    incumbent: dict[str, GateScore],
    measure: GateMeasure,
    candidate_values: tuple[int, ...],
    incumbent_values: tuple[int, ...],
    differences: tuple[int, ...],
) -> None:
    """Gate criterion 2 guards false and missed findings separately (spec §7.5)."""
    vector = paired_vector(candidate, incumbent, measure=measure)

    assert vector.candidate == candidate_values
    assert vector.incumbent == incumbent_values
    assert vector.differences == differences


def test_a_tie_on_different_labels_is_a_zero_difference(tables: LabelTables) -> None:
    """d counts errors, not which labels they are on: one false finding against one missed
    finding is a tie for that study."""
    candidate = {study(1): _score(tables, {"A": "positive", "C": "positive", "D": "positive"})}
    incumbent = {study(1): _score(tables, {"A": "positive"})}

    vector = paired_vector(candidate, incumbent)

    assert vector.candidate == vector.incumbent == (1,)
    assert vector.differences == (0,)


def test_studies_must_be_the_same_on_both_sides(
    candidate: dict[str, GateScore], incumbent: dict[str, GateScore]
) -> None:
    del incumbent[study(2)]

    with pytest.raises(EvaluationError, match="1 "):
        paired_vector(candidate, incumbent)


def test_both_sides_must_be_scored_under_the_same_rule(tables: LabelTables) -> None:
    candidate = {study(1): _score(tables, {}, rule="sensitivity")}
    incumbent = {study(1): _score(tables, {})}

    with pytest.raises(EvaluationError, match="rule"):
        paired_vector(candidate, incumbent)


def test_both_sides_must_collapse_families_alike(tables: LabelTables) -> None:
    candidate = {study(1): _score(tables, {}, collapse_families=True)}
    incumbent = {study(1): _score(tables, {})}

    with pytest.raises(EvaluationError, match="famil"):
        paired_vector(candidate, incumbent)


def test_no_studies_is_an_error() -> None:
    with pytest.raises(EvaluationError, match="no studies"):
        paired_vector({}, {})
