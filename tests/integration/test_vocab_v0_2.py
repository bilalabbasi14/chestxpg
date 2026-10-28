"""Vocabulary v0.2 as the real vocabulary (integrity; spec v0.7 §4.5 "Vocabulary v0.2
changes", V7-1, V7-9).

- OTHER text that is a disguised negative or names an excluded or derived concept is
  dropped on both routes to OTHER (v0.7.1 C.2.6, C.4 item 6): "There is no finding.",
  "Probable no finding." and "There is pneumonia." are never written.
- Negation cues match whole words at the start of the text.
- The sided negative phrase (`lexicon.absent_sided`) is not used by the writer (C3).
- C1 lists `n/a` in the vocabulary, so the schemas offer it exactly where the side is not
  fixed by the region or the crop, and wherever a zone applies.
"""

from typing import Any

import pytest
import yaml

from chestxpg.enums import FailureCode, Side
from chestxpg.executor.runners._items import ItemParser
from chestxpg.executor.runners._writer import render_negative
from chestxpg.state import SentenceKind
from chestxpg.vocab import load_vocabulary
from tests.conftest import SPEC_VOCAB_PATH
from tests.integration.test_seed_graph import NORMAL, SeedStudy

pytestmark = pytest.mark.integrity

VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
V0_2 = "vocabulary v0.2 is not the real vocabulary yet"
DISGUISED = ["no finding", "pneumonia"]
NEVER_WRITTEN = ["There is no finding.", "Probable no finding.", "There is pneumonia."]


def _routes(region: str, text: str) -> dict[str, dict[str, Any]]:
    """The two routes to OTHER (§5.2): concept OTHER with `other_text`, and the text given as
    the concept name."""
    return {
        "other_text": {
            "region": region,
            "concept": "OTHER",
            "other_text": text,
            "assertion": "present_definite",
        },
        "text_as_concept": {"region": region, "concept": text, "assertion": "present_probable"},
    }


def _parser(region: str) -> ItemParser:
    schema = VOCAB.region_output_schema([region], crop_side=None)
    return ItemParser(VOCAB, {region: VOCAB.question_set(region)}, schema, None)


@pytest.mark.xfail(strict=True, reason=V0_2)
def test_real_vocabulary_is_v0_2() -> None:
    assert SPEC_VOCAB_PATH.name == "vocab_v0.2.yaml"
    assert VOCAB.version == "0.2.0-draft"


@pytest.mark.xfail(strict=True, reason=V0_2)
@pytest.mark.parametrize("route", ["other_text", "text_as_concept"])
@pytest.mark.parametrize("text", DISGUISED)
@pytest.mark.parametrize("region", ["lung_right", "heart"])
def test_disguised_other_text_is_dropped_on_both_routes(region: str, text: str, route: str) -> None:
    result = _parser(region).parse({"findings": [_routes(region, text)[route]], "yes_no": []})

    assert result.answers == []
    assert [code for code, _ in result.drops] == [FailureCode.CONCEPT_UNMAPPED]


@pytest.mark.xfail(strict=True, reason=V0_2)
@pytest.mark.parametrize("route", ["other_text", "text_as_concept"])
@pytest.mark.parametrize("text", DISGUISED)
def test_seed_never_writes_no_finding_or_pneumonia(text: str, route: str) -> None:
    """Through the seed: the read is dropped, and the report is the normal one."""
    reads = {
        region: {**NORMAL[region], "findings": [_routes(region, text)[route]]}
        for region in ("lung_right", "heart")
    }
    study = SeedStudy(reads=reads)
    assert study.state.report is not None
    report = study.state.report.text

    assert not any(sentence in report for sentence in NEVER_WRITTEN), report
    assert text not in report.lower()
    assert [f.code for f in study.state.failures] == [FailureCode.CONCEPT_UNMAPPED] * 2


DROPPED_BY_V0_2 = pytest.mark.xfail(strict=True, reason=V0_2)


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("nodule", True),  # "no" is a cue only as a whole word
        ("notched rib", True),  # "not" likewise
        ("resolving density", True),  # "resolved" likewise
        pytest.param("no nodule", False, marks=DROPPED_BY_V0_2),
        pytest.param("Not visible", False, marks=DROPPED_BY_V0_2),  # any case
        pytest.param("absence of density", False, marks=DROPPED_BY_V0_2),  # a two-word cue
        pytest.param("resolved density", False, marks=DROPPED_BY_V0_2),
    ],
)
def test_negation_cues_match_whole_words_at_the_start(text: str, kept: bool) -> None:
    """V7-9: OTHER text starting with a negation cue is dropped; a word that merely starts
    with the same letters is not a cue. (heart does not ask LUNG_LESION, so "nodule", one
    of its synonyms, takes the OTHER route there.)"""
    item = _routes("heart", text)["other_text"]
    result = _parser("heart").parse({"findings": [item], "yes_no": []})

    assert bool(result.answers) is kept, result.drops


@pytest.mark.xfail(strict=True, reason=V0_2)
def test_writer_never_uses_the_sided_negative_phrase() -> None:
    """C3: `lexicon.absent_sided` is in the file but not enabled (open item V13): the
    vocabulary does not expose it, and a normal seed study, whose lung yes/no answers are
    sided, states unsided negatives only."""
    raw = yaml.safe_load(SPEC_VOCAB_PATH.read_text(encoding="utf-8"))["lexicon"]["absent_sided"]
    assert raw["writer_use"] == "not_enabled"
    assert "absent_sided" not in type(VOCAB.lexicon()).model_fields

    study = SeedStudy()
    assert study.state.report is not None
    entries = {e.entry_id: e for e in study.state.evidence}
    assert any(e.side is Side.RIGHT for e in entries.values())  # sided absent entries exist
    negatives = [s for s in study.state.report.sentences if s.kind is SentenceKind.NEGATIVE]
    assert negatives
    for sentence in negatives:
        (concept,) = {entries[i].concept for i in sentence.entry_ids}
        display = VOCAB.concept(concept).display
        assert sentence.text == render_negative(VOCAB, concept)
        sided = {raw["phrase"].format(side_adj=s, display=display) for s in ("right", "left")}
        assert sentence.text not in sided


def test_na_is_offered_exactly_where_side_or_zone_is_not_fixed() -> None:
    """C1: the lungs fix their side, crops fix theirs, and every other region or zone that
    leaves a choice offers `n/a`, so the VLM never has to guess a location."""
    for region in VOCAB.region_ids():
        schema = VOCAB.region_output_schema([region], crop_side=None)
        for branch in schema["properties"]["findings"]["items"]["anyOf"]:
            props = branch["properties"]
            if props["concept"]["const"] == "OTHER":
                continue
            sides, zones = props["side"]["enum"], props["zone"]["enum"]
            if region in ("lung_right", "lung_left"):
                assert sides == [region.removeprefix("lung_")], (region, props)
            else:
                assert "n/a" in sides, (region, props)
            assert "n/a" in zones, (region, props)
    crop = VOCAB.region_output_schema(["pleura"], crop_side=Side.LEFT)
    for branch in crop["properties"]["findings"]["items"]["anyOf"]:
        if branch["properties"]["concept"]["const"] != "OTHER":
            assert branch["properties"]["side"]["enum"] == ["left"]
