"""Optional vocabulary fields for the OTHER runtime checks (spec v0.7 §4.5 "OTHER
mechanism"; V7-9): `blockable_terms` per concept and `negation_cues` at the top level.
Absent fields are empty lists, so vocabulary v0.1 loads unchanged."""

from typing import Any

import pytest
import yaml

from chestxpg.vocab import Vocabulary, VocabularyError, load_vocabulary
from tests.conftest import SPEC_VOCAB_PATH
from tests.unit.vocab.conftest import VALID_MINIMAL, VOCAB_FIXTURES

VALIDATOR_VOCAB = VOCAB_FIXTURES / "validator.yaml"
PENDING = pytest.mark.xfail(
    strict=True, reason="B2.8: the loader does not read blockable_terms or negation_cues yet"
)


@PENDING
def test_blockable_terms_and_negation_cues_are_read_in_file_order() -> None:
    vocab = load_vocabulary(VALIDATOR_VOCAB)

    assert vocab.concept("CHEST_INFECTION").blockable_terms == ["chest infection", "infection"]
    assert vocab.concept("NOTHING_FOUND").blockable_terms == [
        "nothing found",
        "no finding",
        "unremarkable",
    ]
    assert vocab.concept("LUNG_SPOT").blockable_terms == []
    assert vocab.negation_cues() == ["no", "without", "absent", "negative for"]


@PENDING
def test_absent_fields_are_empty_lists() -> None:
    vocab = load_vocabulary(VALID_MINIMAL)

    assert vocab.negation_cues() == []
    assert all(vocab.concept(c).blockable_terms == [] for c in vocab.concept_ids())


@PENDING
def test_returned_lists_are_copies() -> None:
    vocab = load_vocabulary(VALIDATOR_VOCAB)
    vocab.negation_cues().append("changed")
    vocab.concept("CHEST_INFECTION").blockable_terms.append("changed")

    assert "changed" not in vocab.negation_cues()
    assert "changed" not in vocab.concept("CHEST_INFECTION").blockable_terms


@PENDING
@pytest.mark.parametrize("field", ["negation_cues", "blockable_terms"])
def test_a_field_that_is_not_a_list_is_a_structure_problem(field: str) -> None:
    data: dict[str, Any] = yaml.safe_load(VALIDATOR_VOCAB.read_text(encoding="utf-8"))
    if field == "negation_cues":
        data["negation_cues"] = "no"
    else:
        (concept,) = [c for c in data["concepts"] if c["id"] == "CHEST_INFECTION"]
        concept["blockable_terms"] = "infection"

    with pytest.raises(VocabularyError) as exc:
        Vocabulary(data)
    assert {p.code for p in exc.value.problems} == {"structure_invalid"}


@pytest.mark.integrity
@PENDING
def test_spec_vocabulary_v0_1_has_no_terms_yet() -> None:
    """The real terms (PNEUMONIA, NO_FINDING) arrive with vocabulary v0.2 (B2.8 part b)."""
    vocab = load_vocabulary(SPEC_VOCAB_PATH)

    assert vocab.negation_cues() == []
    assert all(vocab.concept(c).blockable_terms == [] for c in vocab.concept_ids())
