"""Normal/abnormal strata (spec v0.7 §8.3, D11; decision 0014): from the CheXpert label file until
CheXbert runs, behind a replaceable source."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR, SPEC_VOCAB_PATH

strata = pytest.importorskip("chestxpg.data.strata")
readers = pytest.importorskip("chestxpg.data.readers")
Stratum = strata.Stratum
CheXpertFileStrata = strata.CheXpertFileStrata
LabelRow = readers.LabelRow

PATHOLOGY = frozenset({"Edema", "Pneumonia"})
ROWS = [
    ("1", {"Edema": 1.0, "Pneumonia": None, "Support Devices": None}),
    ("2", {"Edema": -1.0, "Pneumonia": None, "Support Devices": None}),
    ("3", {"Edema": None, "Pneumonia": 1.0, "Support Devices": None}),
    ("4", {"Edema": 0.0, "Pneumonia": 0.0, "Support Devices": None}),
    ("5", {"Edema": None, "Pneumonia": None, "Support Devices": None}),
    ("6", {"Edema": None, "Pneumonia": None, "Support Devices": 1.0}),
    ("7", {"Edema": 0.0, "Pneumonia": -1.0, "Support Devices": -1.0}),
]


def _source() -> Any:
    rows = [LabelRow(subject_id="9", study_id=study, labels=labels) for study, labels in ROWS]
    return CheXpertFileStrata(rows, PATHOLOGY)


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("study", "expected"),
    [
        ("1", Stratum.ABNORMAL),  # positive
        ("2", Stratum.ABNORMAL),  # uncertain
        ("3", Stratum.ABNORMAL),
        ("4", Stratum.NORMAL),  # negative
        ("5", Stratum.NORMAL),  # blank
        ("6", Stratum.NORMAL),  # a label outside the pathology list
        ("7", Stratum.ABNORMAL),
    ],
)
def test_abnormal_if_any_pathology_label_is_positive_or_uncertain(
    study: str, expected: Any
) -> None:
    assert _source().stratum(study) is expected


def test_a_study_without_a_label_row_has_no_stratum() -> None:
    assert _source().stratum("99") is None


def test_the_source_is_named_for_the_manifest_metadata() -> None:
    assert _source().name == "chexpert-file"


def test_a_source_can_be_replaced_by_anything_with_the_same_shape() -> None:
    class Fixed:
        name = "fixed"

        def stratum(self, study_id: str) -> Any:
            return Stratum.NORMAL

    source: strata.StrataSource = Fixed()

    assert source.stratum("1") is Stratum.NORMAL


# ---------------------------------------------------------------------------
# the label lists come from the vocabulary (hard rule 1)
# ---------------------------------------------------------------------------


def _fixture_vocab(*, heart_is_a_device: bool = False) -> Vocabulary:
    path = FIXTURES_DIR / "vocab" / "validator.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if heart_is_a_device:
        (concept,) = [c for c in data["concepts"] if c["id"] == "BIG_HEART"]
        concept["kind"] = "device"
    return Vocabulary(data)


def test_pathology_labels_leave_out_derived_and_device_concepts() -> None:
    vocab = _fixture_vocab()
    with_device = _fixture_vocab(heart_is_a_device=True)
    derived = vocab.concept("NOTHING_FOUND").chexpert_label
    heart = vocab.concept("BIG_HEART").chexpert_label

    assert derived not in strata.pathology_labels(vocab)
    assert heart in strata.pathology_labels(vocab)
    assert heart not in strata.pathology_labels(with_device)


def test_label_columns_are_every_concept_label() -> None:
    vocab = _fixture_vocab()
    labels = {
        vocab.concept(c).chexpert_label
        for c in vocab.concept_ids()
        if vocab.concept(c).chexpert_label
    }

    assert strata.chexpert_label_columns(vocab) == frozenset(labels)


@pytest.mark.integrity
def test_real_vocabulary_gives_the_twelve_labels_of_the_spec() -> None:
    """§8.3: the 13 non-No-Finding labels minus Support Devices, Pneumonia included. These
    are not the vocabulary's 12 `gate_labels`, which keep Support Devices and drop Pneumonia."""
    vocab = load_vocabulary(SPEC_VOCAB_PATH)

    assert strata.pathology_labels(vocab) == {
        "Atelectasis",
        "Cardiomegaly",
        "Consolidation",
        "Edema",
        "Enlarged Cardiomediastinum",
        "Fracture",
        "Lung Lesion",
        "Lung Opacity",
        "Pleural Effusion",
        "Pleural Other",
        "Pneumonia",
        "Pneumothorax",
    }
    assert strata.chexpert_label_columns(vocab) - strata.pathology_labels(vocab) == {
        "No Finding",
        "Support Devices",
    }


@pytest.mark.integrity
def test_no_chexpert_label_is_hard_coded_in_the_data_module() -> None:
    """Hard rule 1: labels are read from the vocabulary."""
    source = Path(strata.__file__).parent
    labels = strata.chexpert_label_columns(load_vocabulary(SPEC_VOCAB_PATH))
    for path in source.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not [label for label in labels if f'"{label}"' in text], path
