"""The one Evaluator protocol (decision 0015): `score(pairs)` per study, in batches, in input
order, each score carrying the evaluator's name, version and checkpoint hash; and the model
adapters, which load nothing until the optional model dependencies are approved."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from chestxpg.evaluation import (
    AdapterUnavailable,
    CheXbertEvaluator,
    CheXbertLabeler,
    Evaluator,
    GreenCategories,
    GreenEvaluator,
    LabelTables,
    RadGraphEvaluator,
    ReportPair,
    StubCheXbertModel,
    StubGreenModel,
    StubRadGraphModel,
    StudyScore,
    load_chexbert_model,
    load_green_model,
    load_radgraph_model,
)
from chestxpg.vocab import Vocabulary
from tests.unit.evaluation.conftest import study


@pytest.mark.parametrize("bad", ["70000001", "A" * 64, "0" * 63, ""])
def test_a_pair_needs_a_study_hash_in_the_tracer_s_form(bad: str) -> None:
    """Study IDs never reach the evaluators: only 64-hex-digit hashes (decisions 0011, 0014)."""
    with pytest.raises(ValidationError):
        ReportPair(study_hash=bad, generated="a", reference="b")


def test_a_pair_may_hold_an_empty_generated_report() -> None:
    assert ReportPair(study_hash=study(1), generated="", reference="b").generated == ""


def _evaluators(tables: LabelTables, vocab: Vocabulary) -> list[Evaluator]:
    return [
        CheXbertEvaluator(CheXbertLabeler(StubCheXbertModel({}, tables.all_labels), tables)),
        RadGraphEvaluator(StubRadGraphModel({})),
        GreenEvaluator(StubGreenModel({}), GreenCategories.from_vocabulary(vocab)),
    ]


def test_every_evaluator_scores_pairs_in_input_order(
    tables: LabelTables, vocab: Vocabulary
) -> None:
    pairs = [
        ReportPair(study_hash=study(n), generated=f"g{n}", reference=f"r{n}") for n in (3, 1, 2)
    ]

    for evaluator in _evaluators(tables, vocab):
        scores = evaluator.score(pairs)

        assert [s.study_hash for s in scores] == [p.study_hash for p in pairs]
        assert all(isinstance(s, StudyScore) for s in scores)
        assert {s.evaluator for s in scores} == {evaluator.info.name}
        assert {s.version for s in scores} == {evaluator.info.version}


def test_evaluator_names_are_distinct(tables: LabelTables, vocab: Vocabulary) -> None:
    names = [e.info.name for e in _evaluators(tables, vocab)]

    assert names == ["chexbert", "radgraph", "green"]


@pytest.mark.parametrize("loader", [load_chexbert_model, load_radgraph_model, load_green_model])
def test_no_model_adapter_loads_weights_yet(loader: object, tmp_file: Path) -> None:
    """The real models need dependencies that are not approved (decision 0015, open question
    1): an adapter says so instead of loading anything."""
    with pytest.raises(AdapterUnavailable, match="optional"):
        loader(tmp_file)  # type: ignore[operator]
