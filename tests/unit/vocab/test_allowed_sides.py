"""`Vocabulary.allowed_sides`: the side values an answer may carry (decision 0004 amendment).

It must equal the `side` enum of the output schema, so callers that record answers
(state rules) and the schema can never disagree.
"""

from typing import Any

import pytest

from chestxpg.enums import Side
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import SPEC_VOCAB_PATH


@pytest.mark.parametrize(
    ("region", "concept", "expected"),
    [
        ("region_right", "GAMMA", ["right"]),  # fixed by the region
        ("region_left", "ALPHA", ["left"]),
        ("region_mixed", "GAMMA", ["right", "left", "bilateral", "n/a"]),
        ("region_mixed", "DELTA", ["left", "bilateral", "n/a"]),
        ("region_none", "EPSILON", ["n/a"]),
        # OTHER: the region's sides, plus n/a because its side is optional
        ("region_mixed", "OTHER", ["right", "left", "bilateral", "n/a"]),
        ("region_right", "OTHER", ["right", "n/a"]),
    ],
)
def test_allowed_sides(vocab: Vocabulary, region: str, concept: str, expected: list[str]) -> None:
    assert vocab.allowed_sides(region, concept) == expected


def test_allowed_sides_with_crop(vocab: Vocabulary) -> None:
    assert vocab.allowed_sides("region_mixed", "GAMMA", crop_side=Side.LEFT) == ["left"]
    assert vocab.allowed_sides("region_mixed", "OTHER", crop_side=Side.LEFT) == ["left", "n/a"]
    with pytest.raises(ValueError, match="region_left"):
        vocab.allowed_sides("region_left", "GAMMA", crop_side=Side.RIGHT)
    with pytest.raises(ValueError, match="DELTA"):
        vocab.allowed_sides("region_mixed", "DELTA", crop_side=Side.RIGHT)


def test_allowed_sides_unknown_region_or_unasked_concept(vocab: Vocabulary) -> None:
    with pytest.raises(KeyError):
        vocab.allowed_sides("region_nowhere", "GAMMA")
    with pytest.raises(ValueError, match="DELTA"):
        vocab.allowed_sides("region_right", "DELTA")


def _schema_sides(schema: dict[str, Any]) -> dict[tuple[str, str], list[str]]:
    branches = schema["properties"]["findings"]["items"]["anyOf"]
    return {
        (b["properties"]["region"]["const"], b["properties"]["concept"]["const"]): b["properties"][
            "side"
        ]["enum"]
        for b in branches
    }


def _assert_matches_schema(vocab: Vocabulary, crop_side: Side | None = None) -> None:
    for region in vocab.region_ids():
        try:
            schema = vocab.region_output_schema([region], crop_side=crop_side)
        except ValueError:
            continue  # crop side not allowed in this region
        for (r, concept), sides in _schema_sides(schema).items():
            expected = sides
            if concept == "OTHER" and "n/a" not in sides:
                expected = [*sides, "n/a"]  # optional side: an omitted side is recorded as n/a
            assert vocab.allowed_sides(r, concept, crop_side=crop_side) == expected, (r, concept)


def test_allowed_sides_match_schema_fixture(vocab: Vocabulary) -> None:
    for crop in [None, Side.RIGHT, Side.LEFT]:
        _assert_matches_schema(vocab, crop)


@pytest.mark.integrity
def test_allowed_sides_match_schema_spec_vocab() -> None:
    spec = load_vocabulary(SPEC_VOCAB_PATH)
    for crop in [None, Side.RIGHT, Side.LEFT]:
        _assert_matches_schema(spec, crop)
