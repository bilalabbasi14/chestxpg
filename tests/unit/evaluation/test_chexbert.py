"""The CheXbert labeler adapter and the gate evaluator (spec v0.7 §7.5, §10.3; S02 §3.1: each
label blank, positive, negative or uncertain). The model is a stub: the real one is not in
this repository. The adapter labels each distinct text once, in batches, and checks that every
output holds exactly the vocabulary's labels."""

from collections.abc import Mapping, Sequence

import pytest

from chestxpg.evaluation import (
    CHEXBERT_SOURCE,
    CheckpointPin,
    CheXbertEvaluator,
    CheXbertLabeler,
    EvaluationError,
    LabelTables,
    LabelValue,
    ReportPair,
    StubCheXbertModel,
)
from tests.unit.evaluation.conftest import label, labels, study

PIN = CheckpointPin(source=CHEXBERT_SOURCE, revision="rev-1", sha256="ab" * 32)

TABLE = {
    "There is a lung spot.": labels(A="positive"),
    "Possible lung spot.": labels(A="uncertain"),
    "There is a big heart.": labels(D="positive"),
    "Lung spot and air leak.": labels(A="positive", B="positive"),
}


class Recording(StubCheXbertModel):
    """The stub, recording each batch it is given."""

    def __init__(self, table: Mapping[str, Mapping[str, LabelValue]], tables: LabelTables):
        super().__init__(table, tables.all_labels)
        self.batches: list[list[str]] = []

    def label(self, texts: Sequence[str]) -> list[dict[str, LabelValue]]:
        self.batches.append(list(texts))
        return super().label(texts)


@pytest.fixture
def model(tables: LabelTables) -> Recording:
    return Recording(TABLE, tables)


@pytest.fixture
def evaluator(model: Recording, tables: LabelTables) -> CheXbertEvaluator:
    return CheXbertEvaluator(CheXbertLabeler(model, tables))


# ---------------------------------------------------------------------------
# the labeler
# ---------------------------------------------------------------------------


def test_the_stub_labels_unknown_text_blank(tables: LabelTables) -> None:
    (out,) = StubCheXbertModel(TABLE, tables.all_labels).label(["Unlisted text."])

    assert set(out) == set(tables.all_labels)
    assert set(out.values()) == {LabelValue.BLANK}


def test_each_distinct_text_is_labelled_once_in_one_batch(
    model: Recording, tables: LabelTables
) -> None:
    labeler = CheXbertLabeler(model, tables)

    out = labeler.label(["There is a lung spot.", "There is a big heart.", "There is a lung spot."])

    assert model.batches == [["There is a lung spot.", "There is a big heart."]]
    assert [o[label("A")] for o in out] == [
        LabelValue.POSITIVE,
        LabelValue.BLANK,
        LabelValue.POSITIVE,
    ]
    assert out[1][label("D")] is LabelValue.POSITIVE


def test_no_texts_need_no_model_call(model: Recording, tables: LabelTables) -> None:
    assert CheXbertLabeler(model, tables).label([]) == []
    assert model.batches == []


def test_a_model_that_returns_the_wrong_number_of_outputs_is_an_error(
    tables: LabelTables,
) -> None:
    class Short(StubCheXbertModel):
        def label(self, texts: Sequence[str]) -> list[dict[str, LabelValue]]:
            return super().label(texts)[:-1]

    labeler = CheXbertLabeler(Short(TABLE, tables.all_labels), tables)

    with pytest.raises(EvaluationError, match="2 texts"):
        labeler.label(["a", "b"])


def test_a_model_output_missing_a_label_is_an_error(tables: LabelTables) -> None:
    incomplete = labels()
    del incomplete[label("B")]
    labeler = CheXbertLabeler(StubCheXbertModel({"x": incomplete}, tables.all_labels), tables)

    with pytest.raises(EvaluationError, match="Label B"):
        labeler.label(["x"])


# ---------------------------------------------------------------------------
# the gate evaluator
# ---------------------------------------------------------------------------

PAIRS = [
    ReportPair(
        study_hash=study(1), generated="Possible lung spot.", reference="There is a big heart."
    ),
    ReportPair(
        study_hash=study(2),
        generated="Lung spot and air leak.",
        reference="There is a lung spot.",
    ),
]


def test_scores_hold_every_variant_s_counts(evaluator: CheXbertEvaluator) -> None:
    first, second = evaluator.score(PAIRS)
    totals = {k: v for k, v in first.measures.items() if k.count(".") == 1}

    # study 1: generated A uncertain, reference D positive
    assert totals == {
        "primary.false_findings": 1,
        "primary.missed_findings": 1,
        "primary.errors": 2,
        "sensitivity.false_findings": 0,
        "sensitivity.missed_findings": 1,
        "sensitivity.errors": 1,
        "primary_families.false_findings": 1,
        "primary_families.missed_findings": 1,
        "primary_families.errors": 2,
    }
    # study 2: generated A and B, reference A: B is a false finding unless the family collapses
    assert second.measures["primary.errors"] == 1
    assert second.measures["primary_families.errors"] == 0


def test_scores_hold_each_label_s_error_as_zero_or_one(evaluator: CheXbertEvaluator) -> None:
    first, _ = evaluator.score(PAIRS)

    assert first.measures["primary.false_findings.Label A"] == 1
    assert first.measures["primary.missed_findings.Label D"] == 1
    assert first.measures["primary.false_findings.Label D"] == 0
    assert first.measures["sensitivity.false_findings.Label A"] == 0  # uncertain
    assert first.measures["primary_families.false_findings.ab_family"] == 1
    assert "primary.false_findings.Label F" not in first.measures  # outside the gate
    per_label = [k for k in first.measures if k.startswith("primary.") and k.count(".") == 2]
    assert len(per_label) == 2 * 5  # two kinds, five gate labels


def test_the_variants_are_every_rule_then_the_gate_rule_with_families(
    evaluator: CheXbertEvaluator,
) -> None:
    assert evaluator.variants == ("primary", "sensitivity", "primary_families")


def test_gate_scores_give_the_per_label_outcomes(evaluator: CheXbertEvaluator) -> None:
    first, _ = evaluator.gate_scores(PAIRS)

    assert first["primary"].false_findings == 1
    assert first["primary_families"].families_collapsed
    assert first["sensitivity"].rule == "sensitivity"


def test_each_score_is_logged_with_name_version_and_checkpoint(
    model: Recording, tables: LabelTables
) -> None:
    evaluator = CheXbertEvaluator(CheXbertLabeler(model, tables, checkpoint=PIN))

    (score, _) = evaluator.score(PAIRS)

    assert evaluator.info.name == score.evaluator == "chexbert"
    assert score.version == evaluator.info.version
    assert score.checkpoint_sha256 == PIN.sha256
    assert evaluator.info.checkpoint == PIN
    assert score.study_hash == study(1)


def test_a_stub_model_is_marked_simulated(evaluator: CheXbertEvaluator) -> None:
    (score, _) = evaluator.score(PAIRS)

    assert evaluator.info.simulated
    assert score.simulated
    assert score.checkpoint_sha256 is None


def test_all_texts_of_a_batch_are_labelled_in_one_call(
    evaluator: CheXbertEvaluator, model: Recording
) -> None:
    evaluator.score(PAIRS)

    assert len(model.batches) == 1
    assert sorted(model.batches[0]) == sorted(
        {p.generated for p in PAIRS} | {p.reference for p in PAIRS}
    )


def test_scoring_is_deterministic_and_batching_does_not_change_it(
    evaluator: CheXbertEvaluator,
) -> None:
    batch = evaluator.score(PAIRS)

    assert evaluator.score(PAIRS) == batch
    assert [evaluator.score([pair])[0] for pair in PAIRS] == batch


def test_no_pairs_give_no_scores(evaluator: CheXbertEvaluator) -> None:
    assert evaluator.score([]) == []
