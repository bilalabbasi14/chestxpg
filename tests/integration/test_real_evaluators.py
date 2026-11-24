"""The real evaluator models on synthetic text (decision 0015). Marked `gpu`: skipped unless pytest
runs with `--gpu`, the evaluators extra is installed and the local checkpoints are given:

    CHESTXPG_CHEXBERT_CHECKPOINT  chexbert.pth (StanfordAIMI/RRG_scorers)
    CHESTXPG_CHEXBERT_BERT_DIR    a local copy of google-bert/bert-base-uncased (config, vocab)
    CHESTXPG_GREEN_MODEL          a local copy of StanfordAIMI/GREEN-RadLlama2-7b
    CHESTXPG_RADGRAPH_CHECKPOINT  model.tar.gz of PhysioNet radgraph/1.0.0 (credentialed)
    CHESTXPG_RADGRAPH_BERT_DIR    a local copy of PubMedBERT (the transformer it names)

    uv sync --extra evaluators && uv run pytest --gpu tests/integration/test_real_evaluators.py

No network: the adapters load from these paths only. The texts are invented."""

import os
from pathlib import Path

import pytest

from chestxpg.evaluation import (
    CheXbertHeads,
    GreenCategories,
    GreenEvaluator,
    LabelTables,
    LabelValue,
    ReportPair,
    load_chexbert_model,
    load_green_model,
    load_radgraph_model,
    parse_annotation,
    parse_green_output,
)
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH

pytestmark = pytest.mark.gpu

VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
HEADS_FILE = REPO_ROOT / "config" / "chexbert.yaml"


def _path(variable: str) -> Path:
    value = os.environ.get(variable)
    if not value:
        pytest.skip(f"set {variable}")
    return Path(value)


@pytest.fixture(scope="module")
def chexbert() -> object:
    pytest.importorskip("torch")
    pytest.importorskip("transformers")
    tables = LabelTables.from_vocabulary(VOCAB)
    return load_chexbert_model(
        _path("CHESTXPG_CHEXBERT_CHECKPOINT"),
        bert_dir=_path("CHESTXPG_CHEXBERT_BERT_DIR"),
        heads=CheXbertHeads.from_file(HEADS_FILE, tables),
    )


def test_chexbert_labels_a_stated_finding_positive_and_a_negated_one_negative(
    chexbert: object,
) -> None:
    positive, negative = chexbert.label(  # type: ignore[attr-defined]
        ["There is a large right pleural effusion.", "No pneumothorax."]
    )

    assert positive["Pleural Effusion"] is LabelValue.POSITIVE
    assert negative["Pneumothorax"] is LabelValue.NEGATIVE
    assert set(positive) == set(LabelTables.from_vocabulary(VOCAB).all_labels)


def test_chexbert_is_deterministic_and_batching_does_not_change_it(chexbert: object) -> None:
    texts = ["Mild cardiomegaly.", "", "Possible left lower lobe atelectasis."]

    batch = chexbert.label(texts)  # type: ignore[attr-defined]

    assert chexbert.label(texts) == batch  # type: ignore[attr-defined]
    assert [chexbert.label([t])[0] for t in texts] == batch  # type: ignore[attr-defined]


@pytest.fixture(scope="module")
def green() -> object:
    pytest.importorskip("torch")
    pytest.importorskip("green_score")
    return load_green_model(_path("CHESTXPG_GREEN_MODEL"))


def test_green_output_parses_in_the_documented_format(green: object) -> None:
    text = "Heart size is normal. There is a small left pleural effusion."
    (output,) = green.judge([(text, text)])  # type: ignore[attr-defined]

    assert parse_green_output(output).section_found


def test_green_counts_through_the_evaluator(green: object) -> None:
    evaluator = GreenEvaluator(green, GreenCategories.from_vocabulary(VOCAB))  # type: ignore[arg-type]
    pair = ReportPair(
        study_hash="0" * 64,
        generated="There is a large right pneumothorax.",
        reference="The lungs are clear. No pneumothorax.",
    )

    (score,) = evaluator.score([pair])

    assert score.measures["unparsed"] == 0
    assert isinstance(score.measures["significant_errors"], int)


@pytest.fixture(scope="module")
def radgraph() -> object:
    pytest.importorskip("torch")
    pytest.importorskip("radgraph")
    return load_radgraph_model(
        _path("CHESTXPG_RADGRAPH_CHECKPOINT"), bert_dir=_path("CHESTXPG_RADGRAPH_BERT_DIR")
    )


def _labels(annotation: object) -> dict[str, str]:
    return {e.tokens: e.label for e in parse_annotation(annotation).entities}  # type: ignore[arg-type]


def test_radgraph_reads_present_absent_and_uncertain_observations(radgraph: object) -> None:
    present, absent, uncertain = radgraph.annotate(  # type: ignore[attr-defined]
        ["There is a small right pleural effusion.", "No pneumothorax.", "Possible cardiomegaly."]
    )

    assert _labels(present)["effusion"] == "OBS-DP"
    assert _labels(present)["pleural"] == "ANAT-DP"
    assert _labels(absent) == {"pneumothorax": "OBS-DA"}
    assert _labels(uncertain) == {"cardiomegaly": "OBS-U"}
    assert any(r.type == "located_at" for r in parse_annotation(present).relations)  # type: ignore[arg-type]


def test_radgraph_is_deterministic_and_batching_does_not_change_it(radgraph: object) -> None:
    texts = ["The lungs are clear.", "", "Mild pulmonary edema."]

    batch = radgraph.annotate(texts)  # type: ignore[attr-defined]

    assert radgraph.annotate(texts) == batch  # type: ignore[attr-defined]
    assert [radgraph.annotate([t])[0] for t in texts] == batch  # type: ignore[attr-defined]
