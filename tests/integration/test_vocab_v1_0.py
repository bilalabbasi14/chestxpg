"""Vocabulary v1.0.0, frozen at M2b (integrity; researcher decisions 2026-11-24, M2b-freeze):
v0.3's content unchanged, status fields only (C14-C17): frozen metadata, the clinical-review
fields recorded as researcher-defined, the lexicon frozen with its round-trip result, the
second lexicon written with its SHA-256, and a resolution for every open item."""

import hashlib
from typing import Any

import pytest
import yaml

from chestxpg.vocab import load_lexicon, load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_DIR, SPEC_VOCAB_PATH

pytestmark = pytest.mark.integrity

V3_PATH = SPEC_DIR / "vocab_v0.3.yaml"
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
V3 = load_vocabulary(V3_PATH)
# the fields C14-C17 change; everything else is v0.3's
STATUS_KEYS = {"review", "resolution"}


def _raw(path: Any) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


RAW = _raw(SPEC_VOCAB_PATH)


def test_real_vocabulary_is_the_frozen_v1_0() -> None:
    assert SPEC_VOCAB_PATH.name == "vocab_v1.0.yaml"
    assert VOCAB.version == "1.0.0"
    assert RAW["metadata"]["frozen"] is True
    assert RAW["metadata"]["previous_version"] == "0.3.0-draft"


def _reviews(value: Any) -> list[Any]:
    if isinstance(value, dict):
        own = [value["review"]] if "review" in value else []
        return own + [r for v in value.values() for r in _reviews(v)]
    if isinstance(value, list):
        return [r for v in value for r in _reviews(v)]
    return []


def test_every_pending_clinical_review_is_now_researcher_defined() -> None:
    old, new = _reviews(_raw(V3_PATH)), _reviews(RAW)
    assert set(old) == {"pending_clinical"}
    assert new == ["researcher_defined"] * len(old)
    assert "pending_clinical" not in SPEC_VOCAB_PATH.read_text(encoding="utf-8")


def _strip(value: Any) -> Any:
    """`value` without the status fields, with researcher_defined read as pending_clinical."""
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if k not in STATUS_KEYS}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    if isinstance(value, str):
        return value.replace("researcher_defined", "pending_clinical")
    return value


def test_the_content_is_v0_3s() -> None:
    old, new = _raw(V3_PATH), RAW
    for key in set(old) | set(new):
        if key in ("metadata", "lexicon", "open_items"):
            continue
        assert _strip(new[key]) == _strip(old[key]), key
    lexicon_old, lexicon_new = dict(old["lexicon"]), dict(new["lexicon"])
    for lexicon in (lexicon_old, lexicon_new):
        lexicon.pop("status")
        lexicon.pop("second_lexicon")
        lexicon["round_trip_test"] = dict(lexicon["round_trip_test"])
    lexicon_new["round_trip_test"].pop("result")
    assert lexicon_new == lexicon_old
    assert [_strip(i) for i in new["open_items"]] == [_strip(i) for i in old["open_items"]]


def test_what_the_code_reads_is_unchanged() -> None:
    assert VOCAB.concept_ids() == V3.concept_ids()
    assert all(VOCAB.concept(c) == V3.concept(c) for c in V3.concept_ids())
    assert all(VOCAB.question_set(r) == V3.question_set(r) for r in V3.region_ids())
    assert VOCAB.lexicon() == V3.lexicon()
    assert VOCAB.negation_cues() == V3.negation_cues()


def test_the_lexicon_is_frozen_with_its_round_trip_result() -> None:
    lexicon = RAW["lexicon"]
    assert lexicon["status"] == "frozen"
    result = lexicon["round_trip_test"]["result"]
    assert (
        set(result["vocabulary_lexicon"])
        == set(result["second_lexicon"])
        == {
            "chexbert",
            "radgraph",
        }
    )
    assert result["limitations"]


def test_the_second_lexicon_is_the_recorded_file() -> None:
    second = RAW["lexicon"]["second_lexicon"]
    path = REPO_ROOT / second["file"]
    assert second["status"] == "written"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == second["sha256"]
    assert _raw(path)["lexicon"]["status"] == "frozen"
    load_lexicon(path)


def test_every_open_item_has_a_resolution() -> None:
    assert all(item.get("resolution") for item in RAW["open_items"])
