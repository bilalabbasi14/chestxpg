"""`Vocabulary.evaluator_mapping`: an evaluator's block of the vocabulary file as written, for the
evaluation module, which reads and checks the tables the loader does not use (spec v0.7 §7.5,
§8.3, §10.1; decision 0004 amendment 2026-11-07)."""

import pytest

from chestxpg.vocab import load_vocabulary
from tests.unit.vocab.conftest import VALID_MINIMAL, VOCAB_FIXTURES

EVALUATION_VOCAB = VOCAB_FIXTURES / "evaluation.yaml"


def test_the_block_is_returned_as_written() -> None:
    block = load_vocabulary(EVALUATION_VOCAB).evaluator_mapping("chexbert")

    assert block["gate_labels"] == ["Label A", "Label B", "Label C", "Label D", "Label E"]
    assert block["assertion_rule"]["primary"] == {
        "asserted": ["positive", "uncertain"],
        "not_asserted": ["negative", "blank"],
    }
    assert block["family_collapse_sensitivity"] == {"ab_family": ["Label A", "Label B"]}
    assert block["strata"]["asserted_means"] == ["positive", "uncertain"]


def test_a_block_the_loader_does_not_check_is_returned_too() -> None:
    vocab = load_vocabulary(VALID_MINIMAL)

    assert vocab.evaluator_mapping("other_evaluator") == {
        "role": "secondary_robustness",
        "mapping": "none_required",
    }


def test_the_block_is_a_deep_copy() -> None:
    vocab = load_vocabulary(EVALUATION_VOCAB)
    vocab.evaluator_mapping("chexbert")["assertion_rule"]["primary"]["asserted"].append("blank")

    assert vocab.evaluator_mapping("chexbert")["assertion_rule"]["primary"]["asserted"] == [
        "positive",
        "uncertain",
    ]


def test_an_unknown_evaluator_is_a_key_error() -> None:
    with pytest.raises(KeyError):
        load_vocabulary(EVALUATION_VOCAB).evaluator_mapping("no_such_evaluator")
