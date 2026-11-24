"""Lexicon, limitation sentences and the OTHER token limit (spec §4.5, D14; decision 0010)."""

from typing import Any

import pytest
import yaml

from chestxpg.enums import Assertion
from chestxpg.vocab import Lexicon, Vocabulary, VocabularyError, load_lexicon, load_vocabulary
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


# ---- a lexicon file of its own and the swap (spec §11.6 item 10; V7-11) --------------------


def _lexicon_file(tmp_path: Any, body: Any) -> Any:
    path = tmp_path / "lexicon.yaml"
    path.write_text(yaml.safe_dump(body), encoding="utf-8")
    return path


def test_absent_sided_is_checked_but_not_exposed() -> None:
    sided = {**LEXICON, "absent_sided": {"phrase": "No {side_adj} {display}.", "writer_use": "x"}}
    assert "absent_sided" not in Vocabulary(_data(sided)).lexicon().model_dump()
    with pytest.raises(VocabularyError) as exc:
        Vocabulary(_data({**LEXICON, "absent_sided": {"phrase": "No {zone}."}}))
    assert {p.code for p in exc.value.problems} == {"lexicon_invalid"}


def test_load_lexicon_reads_a_lexicon_file(tmp_path: Any) -> None:
    lexicon = load_lexicon(_lexicon_file(tmp_path, {"lexicon": {**LEXICON, "status": "draft"}}))
    assert lexicon.assertion_phrases[Assertion.ABSENT] == "No {display}."
    assert lexicon.other_present == "There is {side_adj} {other_text}."


@pytest.mark.parametrize(
    "body",
    [
        {"words": LEXICON},  # not the single key lexicon
        {"lexicon": LEXICON, "extra": 1},
        {"lexicon": {**LEXICON, "zone_phrase": " in the zone"}},  # no {zone}
        {"lexicon": {"zone_phrase": " in the {zone} zone"}},  # fields missing
    ],
)
def test_load_lexicon_refuses_a_malformed_file(tmp_path: Any, body: Any) -> None:
    with pytest.raises(VocabularyError) as exc:
        load_lexicon(_lexicon_file(tmp_path, body))
    assert {p.code for p in exc.value.problems} == {"lexicon_invalid"}


def test_with_lexicon_swaps_only_the_lexicon() -> None:
    vocab = Vocabulary(_data(LEXICON))
    other = Lexicon(
        assertion_phrases={a: f"{a.value} {{display}}." for a in Assertion},
        zone_phrase=" at {zone}",
        other_present="{other_text} seen.",
    )
    swapped = vocab.with_lexicon(other)
    assert swapped.lexicon() == other
    assert vocab.lexicon().assertion_phrases[Assertion.ABSENT] == "No {display}."
    assert swapped.concept_ids() == vocab.concept_ids()
    assert swapped.region_ids() == vocab.region_ids()


@pytest.mark.integrity
def test_the_second_lexicon_loads_and_differs_from_the_first() -> None:
    from tests.conftest import REPO_ROOT

    second = load_lexicon(REPO_ROOT / "config" / "lexicon_second.yaml")
    first = load_vocabulary(SPEC_VOCAB_PATH).lexicon()
    for assertion in Assertion:
        assert second.assertion_phrases[assertion] != first.assertion_phrases[assertion]
    assert second.zone_phrase != first.zone_phrase
    assert second.other_present != first.other_present
