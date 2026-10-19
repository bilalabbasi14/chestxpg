"""Concept synonyms exposed for the edge-text linter (spec §7.4 "active concept display names
or synonyms"; decision 0009)."""

from typing import Any

import pytest
import yaml

from chestxpg.vocab import Vocabulary, VocabularyError, load_vocabulary
from tests.conftest import SPEC_VOCAB_PATH
from tests.unit.vocab.conftest import VALID_MINIMAL, VOCAB_FIXTURES

VALIDATOR_VOCAB = VOCAB_FIXTURES / "validator.yaml"


def test_synonyms_are_exposed_in_file_order() -> None:
    vocab = load_vocabulary(VALIDATOR_VOCAB)

    assert vocab.concept("LUNG_SPOT").synonyms == ["spot", "lung nodule"]
    assert vocab.concept("OLD_SCAR").synonyms == ["scarring"]  # inactive concepts too


def test_concept_without_synonyms_has_an_empty_list() -> None:
    vocab = load_vocabulary(VALID_MINIMAL)

    assert vocab.concept("ALPHA").synonyms == []
    assert vocab.concept("OTHER").synonyms == []


def test_synonyms_list_is_a_copy() -> None:
    vocab = load_vocabulary(VALIDATOR_VOCAB)
    vocab.concept("LUNG_SPOT").synonyms.append("changed")

    assert vocab.concept("LUNG_SPOT").synonyms == ["spot", "lung nodule"]


def test_non_list_synonyms_are_a_structure_problem() -> None:
    data: dict[str, Any] = yaml.safe_load(VALIDATOR_VOCAB.read_text(encoding="utf-8"))
    data["concepts"][0]["synonyms"] = "spot"

    with pytest.raises(VocabularyError) as exc:
        Vocabulary(data)
    assert {p.code for p in exc.value.problems} == {"structure_invalid"}


@pytest.mark.integrity
def test_spec_vocabulary_synonyms_match_the_file() -> None:
    raw: dict[str, Any] = yaml.safe_load(SPEC_VOCAB_PATH.read_text(encoding="utf-8"))
    vocab = load_vocabulary(SPEC_VOCAB_PATH)

    for concept in raw["concepts"]:
        assert vocab.concept(concept["id"]).synonyms == concept.get("synonyms", []), concept["id"]


def test_concept_ids_lists_every_concept_in_file_order() -> None:
    """The linter needs inactive concepts' terms too (spec §7.4)."""
    vocab = load_vocabulary(VALIDATOR_VOCAB)

    assert vocab.concept_ids() == [
        "LUNG_SPOT",
        "AIR_LEAK",
        "PLEURAL_FLUID",
        "BIG_HEART",
        "FLUID_OTHER",
        "CHEST_INFECTION",
        "NOTHING_FOUND",
        "OLD_SCAR",
        "OTHER",
    ]
    assert set(vocab.active_concept_ids()) < set(vocab.concept_ids())
