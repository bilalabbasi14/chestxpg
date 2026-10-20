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
