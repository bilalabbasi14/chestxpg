"""The one Evaluator protocol (decision 0015): `score(pairs)` per study, in batches, in input
order, each score carrying the evaluator's name, version and checkpoint hash; and the model
adapters, which load nothing until the optional model dependencies are approved."""

import importlib.util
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


def _installed(*modules: str) -> bool:
    return all(importlib.util.find_spec(m) is not None for m in modules)


@pytest.mark.skipif(_installed("torch", "transformers"), reason="the evaluators extra is installed")
def test_without_the_extra_the_chexbert_adapter_says_how_to_install_it(
    tmp_file: Path, tmp_path: Path
) -> None:
    with pytest.raises(AdapterUnavailable, match="--extra evaluators"):
        load_chexbert_model(tmp_file, bert_dir=tmp_path, heads=None)  # type: ignore[arg-type]


@pytest.mark.skipif(_installed("torch", "green_score"), reason="the evaluators extra is installed")
def test_without_the_extra_the_green_adapter_says_how_to_install_it(tmp_path: Path) -> None:
    with pytest.raises(AdapterUnavailable, match="--extra evaluators"):
        load_green_model(tmp_path)


@pytest.mark.skipif(_installed("torch", "radgraph"), reason="the evaluators extra is installed")
def test_without_the_extra_the_radgraph_adapter_says_how_to_install_it(tmp_file: Path) -> None:
    with pytest.raises(AdapterUnavailable, match="--extra evaluators"):
        load_radgraph_model(tmp_file, bert_dir=tmp_file.parent)


def test_stub_models_describe_themselves_as_simulated() -> None:
    for model in (StubCheXbertModel({}, []), StubRadGraphModel({}), StubGreenModel({})):
        assert model.description.simulated
        assert model.description.implementation == "stub"
