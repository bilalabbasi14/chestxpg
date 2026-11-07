"""The evaluation module on the real vocabulary (docs/spec/vocab_v0.2.yaml): the tables it reads
are the ones the spec names (v0.7 §7.5, §8.3, §10.1; D5-D8, D11), and none of them is written in
the module's code (hard rule 1). The spec's label names appear here, in a test, on purpose."""

from pathlib import Path

import pytest

import chestxpg.evaluation
from chestxpg.data.strata import pathology_labels
from chestxpg.evaluation import GATE_RULE, GreenCategories, LabelTables, LabelValue
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH

pytestmark = pytest.mark.integrity

VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
TABLES = LabelTables.from_vocabulary(VOCAB)

GATE_LABELS = {
    "Enlarged Cardiomediastinum",
    "Cardiomegaly",
    "Lung Opacity",
    "Lung Lesion",
    "Edema",
    "Consolidation",
    "Atelectasis",
    "Pneumothorax",
    "Pleural Effusion",
    "Pleural Other",
    "Fracture",
    "Support Devices",
}


def test_the_labeler_has_the_fourteen_labels() -> None:
    assert len(TABLES.all_labels) == 14
    assert set(TABLES.all_labels) - GATE_LABELS == {"No Finding", "Pneumonia"}


def test_the_gate_labels_are_the_twelve_of_the_spec() -> None:
    """§7.5: No Finding (derived) and Pneumonia (not assessed, D7) are excluded."""
    assert set(TABLES.gate_labels) == GATE_LABELS
    assert len(TABLES.gate_labels) == 12


def test_the_primary_rule_asserts_positive_and_uncertain_and_decides_the_gate() -> None:
    """D6: uncertain = asserted, so hedging cannot buy gate gains."""
    assert TABLES.rules[GATE_RULE] == {LabelValue.POSITIVE, LabelValue.UNCERTAIN}


def test_the_sensitivity_rule_asserts_positive_only() -> None:
    assert TABLES.rules["sensitivity"] == {LabelValue.POSITIVE}


def test_the_parenchymal_family_is_the_five_labels_of_d8() -> None:
    assert {name: set(members) for name, members in TABLES.families.items()} == {
        "parenchymal": {"Lung Opacity", "Consolidation", "Atelectasis", "Edema", "Lung Lesion"}
    }


def test_pleural_other_maps_to_no_concept() -> None:
    """Its errors are untraced (spec §7.2)."""
    assert TABLES.inverse_map["Pleural Other"] == ()
    assert TABLES.inverse_map["Support Devices"] == ("SUPPORT_DEVICE",)


def test_the_strata_labels_agree_with_the_m0_pipeline_s() -> None:
    """§8.3: the vocabulary's strata list is the 12 labels the M0 pipeline derives from the
    concepts (Pneumonia in; No Finding and Support Devices out), with the primary rule's
    values. If the two ever differ, CheXpert-file and CheXbert strata would disagree."""
    assert set(TABLES.strata_labels) == pathology_labels(VOCAB)
    assert TABLES.strata_asserted == TABLES.rules[GATE_RULE]
    assert "Pneumonia" in TABLES.strata_labels
    assert "Support Devices" not in TABLES.strata_labels


def test_green_counts_categories_a_to_d_and_leaves_out_e_and_f() -> None:
    """§10.1: (e) and (f) are comparison categories, excluded by decision."""
    categories = GreenCategories.from_vocabulary(VOCAB)

    assert categories.used == {
        "a": "false_finding",
        "b": "missed_finding",
        "c": "location_laterality",
        "d": "severity",
    }
    assert set(categories.excluded) == {"e", "f"}


def test_no_label_is_hard_coded_in_the_evaluation_module() -> None:
    """Hard rule 1: labels and family names come from the vocabulary."""
    source = Path(chestxpg.evaluation.__file__).parent
    names = [*TABLES.all_labels, *TABLES.families]
    for path in sorted(source.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert not [name for name in names if f'"{name}"' in text or f"'{name}'" in text], path


# CheXbert's head order as its authors' code gives it (stanfordmlgroup/CheXbert,
# src/constants.py CONDITIONS): 13 heads of 4 classes, then No Finding with 2.
CHEXBERT_CONDITIONS = [
    "Enlarged Cardiomediastinum",
    "Cardiomegaly",
    "Lung Opacity",
    "Lung Lesion",
    "Edema",
    "Consolidation",
    "Pneumonia",
    "Atelectasis",
    "Pneumothorax",
    "Pleural Effusion",
    "Pleural Other",
    "Fracture",
    "Support Devices",
    "No Finding",
]


def test_the_chexbert_heads_file_follows_chexbert_s_own_order_and_encoding() -> None:
    from chestxpg.evaluation import CheXbertHeads

    heads = CheXbertHeads.from_file(REPO_ROOT / "config" / "chexbert.yaml", TABLES)

    assert [h.label for h in heads.heads] == CHEXBERT_CONDITIONS
    assert [h.classes for h in heads.heads] == [4] * 13 + [2]
    # CLASS_MAPPING: 0 blank, 1 positive, 2 negative, 3 uncertain
    assert [c.value for c in heads.classes] == ["blank", "positive", "negative", "uncertain"]
    assert (heads.max_tokens, heads.batch_size) == (512, 18)
