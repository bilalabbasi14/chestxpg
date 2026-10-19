"""Lexicon, limitation sentences and the OTHER token limit (spec §4.5, D14; decision 0010)."""

from typing import Any

import pytest
import yaml

from chestxpg.enums import Assertion
from chestxpg.vocab import Lexicon, Vocabulary, VocabularyError, load_vocabulary
from tests.conftest import SPEC_VOCAB_PATH
from tests.unit.vocab.conftest import VALID_MINIMAL

LEXICON: dict[str, Any] = {
    "assertion_phrases": {
        "present_definite": "There is {side_adj} {display}{zone_phr}.",
        "present_probable": "Probable {side_adj} {display}{zone_phr}.",
        "indeterminate": "Possible {side_adj} {display}{zone_phr}.",
        "absent": "No {display}.",
    },
    "zone_phrase": " in the {zone} zone",
    "device_present": "{subtype_display} is present.",
    "other_present": "There is {side_adj} {other_text}.",
}


def _data(lexicon: dict[str, Any] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(VALID_MINIMAL.read_text(encoding="utf-8"))
    if lexicon is not None:
        data["lexicon"] = lexicon
    return data


def test_lexicon_is_read_from_the_file() -> None:
    lexicon = Vocabulary(_data(LEXICON)).lexicon()

    assert isinstance(lexicon, Lexicon)
    assert lexicon.assertion_phrases[Assertion.ABSENT] == "No {display}."
    assert lexicon.zone_phrase == " in the {zone} zone"
    assert lexicon.other_present == "There is {side_adj} {other_text}."
    assert lexicon.device_present == "{subtype_display} is present."


def test_missing_lexicon_raises_when_asked_for() -> None:
    vocab = Vocabulary(_data())

    with pytest.raises(VocabularyError) as exc:
        vocab.lexicon()
    assert {p.code for p in exc.value.problems} == {"lexicon_missing"}


@pytest.mark.parametrize(
    "broken",
    [
        {"assertion_phrases": {"present_definite": "There is {display}."}},  # assertions missing
        {"assertion_phrases": {**LEXICON["assertion_phrases"], "absent": "No {unknown}."}},
        {"zone_phrase": " in the zone"},  # no {zone}
        {"other_present": "There is something."},  # no {other_text}
    ],
)
def test_malformed_lexicon_is_rejected(broken: dict[str, Any]) -> None:
    with pytest.raises(VocabularyError) as exc:
        Vocabulary(_data({**LEXICON, **broken}))
    assert {p.code for p in exc.value.problems} == {"lexicon_invalid"}


def test_limitation_sentence_per_region() -> None:
    vocab = Vocabulary(_data())

    assert vocab.limitation_sentence("region_none") == (
        "The region without side is not adequately assessed."
    )
    with pytest.raises(KeyError):
        vocab.limitation_sentence("region_nowhere")


def test_other_token_limit() -> None:
    assert Vocabulary(_data()).other_max_tokens() == 8


def test_other_token_limit_is_required() -> None:
    data = _data()
    (other,) = [c for c in data["concepts"] if c["id"] == "OTHER"]
    del other["constraints"]["max_tokens"]

    with pytest.raises(VocabularyError) as exc:
        Vocabulary(data)
    assert {p.code for p in exc.value.problems} == {"structure_invalid"}


@pytest.mark.integrity
def test_spec_vocabulary_lexicon_and_limitation_sentences() -> None:
    raw = yaml.safe_load(SPEC_VOCAB_PATH.read_text(encoding="utf-8"))
    vocab = load_vocabulary(SPEC_VOCAB_PATH)

    phrases = vocab.lexicon().assertion_phrases
    assert {a.value: p for a, p in phrases.items()} == raw["lexicon"]["assertion_phrases"]
    for region in vocab.region_ids():
        assert vocab.limitation_sentence(region) == raw["regions"][region]["limitation_sentence"]
    assert vocab.other_max_tokens() == 8
