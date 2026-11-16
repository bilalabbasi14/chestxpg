"""Draft classifier label -> concept table and its loader (spec §9.2, §20 #39; decision 0012)."""

from pathlib import Path

import pytest

from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    ClassifierLabel,
    ClassifierTableError,
    load_classifier_table,
)
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH

TABLE = REPO_ROOT / DEFAULT_CLASSIFIER_TABLE


def _table(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "classifier_table.yaml"
    path.write_bytes(text.encode("utf-8"))
    return path


def test_loader_maps_labels_to_concepts_and_thresholds(tmp_path: Path, vocab: Vocabulary) -> None:
    path = _table(
        tmp_path, "labels:\n  effusion:\n    concept: PLEURAL_FLUID\n    threshold: 0.4\n"
    )

    assert load_classifier_table(path, vocab) == {
        "effusion": ClassifierLabel(concept="PLEURAL_FLUID", threshold=0.4)
    }


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("labels: {}\n", "no labels"),
        ("rows: []\n", "top-level key 'labels'"),
        ("labels:\n  x:\n    concept: NOT_A_CONCEPT\n    threshold: 0.5\n", "not an active"),
        ("labels:\n  x:\n    concept: PLEURAL_FLUID\n    threshold: 1.5\n", "threshold"),
        ("labels:\n  x:\n    concept: PLEURAL_FLUID\n    threshold: true\n", "threshold"),
        ("labels:\n  x:\n    concept: PLEURAL_FLUID\n", "concept and threshold"),
        ("labels:\n  x:\n    concept: PLEURAL_FLUID\n    threshold: 0.5\n    extra: 1\n", "keys"),
        ("labels: [\n", "cannot parse"),
        ("labels:\n  '':\n    concept: PLEURAL_FLUID\n    threshold: 0.5\n", "non-empty"),
    ],
    ids=[
        "empty",
        "no-labels-key",
        "unknown-concept",
        "threshold-range",
        "threshold-bool",
        "missing-threshold",
        "extra-key",
        "bad-yaml",
        "empty-label",
    ],
)
def test_loader_rejects_malformed_tables(
    tmp_path: Path, vocab: Vocabulary, text: str, message: str
) -> None:
    with pytest.raises(ClassifierTableError, match=message):
        load_classifier_table(_table(tmp_path, text), vocab)


def test_unreadable_table_is_a_table_error(tmp_path: Path, vocab: Vocabulary) -> None:
    with pytest.raises(ClassifierTableError, match="cannot read"):
        load_classifier_table(tmp_path / "missing.yaml", vocab)


@pytest.mark.integrity
def test_committed_draft_table_is_cardiomegaly_only() -> None:
    table = load_classifier_table(TABLE, load_vocabulary(SPEC_VOCAB_PATH))

    assert table == {"Cardiomegaly": ClassifierLabel(concept="CARDIOMEGALY", threshold=0.5)}
    assert "DRAFT(spec§20#39)" in TABLE.read_text(encoding="utf-8")


@pytest.mark.xfail(strict=True, reason="two labels may still map to one concept")
def test_two_labels_for_one_concept_are_refused(tmp_path: Path, vocab: Vocabulary) -> None:
    """The runner keeps one verdict per concept, so a second label would silently replace
    the first (decision 0019)."""
    text = (
        "labels:\n  effusion:\n    concept: PLEURAL_FLUID\n    threshold: 0.5\n"
        "  fluid:\n    concept: PLEURAL_FLUID\n    threshold: 0.5\n"
    )
    with pytest.raises(ClassifierTableError, match=r"'PLEURAL_FLUID' .*'effusion'"):
        load_classifier_table(_table(tmp_path, text), vocab)


# The outputs of TorchXRayVision 1.5.7's `densenet121-res224-all` weights, copied from the
# library's `model_urls` (every one has an operating threshold).
XRV_ALL_LABELS = frozenset(
    {
        "Atelectasis", "Consolidation", "Infiltration", "Pneumothorax", "Edema", "Emphysema",
        "Fibrosis", "Effusion", "Pneumonia", "Pleural_Thickening", "Cardiomegaly", "Nodule",
        "Mass", "Hernia", "Lung Lesion", "Fracture", "Lung Opacity", "Enlarged Cardiomediastinum",
    }
)  # fmt: skip


@pytest.mark.integrity
@pytest.mark.xfail(strict=True, reason="the table is still the one-row draft")
def test_committed_table_maps_every_active_concept_the_weights_cover() -> None:
    """Decision 0019: one label per covered active concept, each at the placeholder 0.5.
    SUPPORT_DEVICE has no output in these weights."""
    vocabulary = load_vocabulary(SPEC_VOCAB_PATH)
    table = load_classifier_table(TABLE, vocabulary)

    assert set(table) <= XRV_ALL_LABELS
    assert {label: row.concept for label, row in table.items()} == {
        "Atelectasis": "ATELECTASIS",
        "Cardiomegaly": "CARDIOMEGALY",
        "Consolidation": "CONSOLIDATION",
        "Edema": "EDEMA",
        "Effusion": "PLEURAL_EFFUSION",
        "Enlarged Cardiomediastinum": "ENLARGED_CARDIOMEDIASTINUM",
        "Fracture": "FRACTURE",
        "Lung Lesion": "LUNG_LESION",
        "Lung Opacity": "LUNG_OPACITY",
        "Pneumothorax": "PNEUMOTHORAX",
    }
    assert set(vocabulary.active_concept_ids()) - {r.concept for r in table.values()} == {
        "SUPPORT_DEVICE"
    }
    assert {row.threshold for row in table.values()} == {0.5}
    assert "DRAFT(spec§20#39)" in TABLE.read_text(encoding="utf-8")
