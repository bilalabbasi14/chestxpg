"""Question sets (spec §3.2, decision D12) and their union for merged regions."""

import pytest

from chestxpg.vocab import MergedQuestionSet, QuestionSet, Vocabulary

INACTIVE = ["ZETA", "ETA", "THETA", "IOTA"]


@pytest.mark.parametrize(
    ("region", "findings", "yes_no"),
    [
        ("region_right", ["ALPHA", "BETA", "GAMMA", "OTHER"], ["ALPHA", "GAMMA"]),
        ("region_left", ["ALPHA", "BETA", "GAMMA", "OTHER"], ["ALPHA", "GAMMA"]),
        ("region_mixed", ["GAMMA", "DELTA", "OTHER"], ["GAMMA"]),
        ("region_none", ["EPSILON", "OTHER"], ["EPSILON"]),
    ],
)
def test_question_set_is_asks_plus_other_and_pertinent_negative_yes_no(
    vocab: Vocabulary, region: str, findings: list[str], yes_no: list[str]
) -> None:
    assert vocab.question_set(region) == QuestionSet(
        region=region, finding_concepts=findings, yes_no_concepts=yes_no
    )


def test_unknown_region_raises_key_error(vocab: Vocabulary) -> None:
    with pytest.raises(KeyError):
        vocab.question_set("region_nowhere")


def test_merged_question_set_is_ordered_union_without_duplicates(vocab: Vocabulary) -> None:
    assert vocab.merged_question_set(["region_right", "region_mixed"]) == MergedQuestionSet(
        regions=["region_right", "region_mixed"],
        finding_concepts=["ALPHA", "BETA", "GAMMA", "DELTA", "OTHER"],
        yes_no_concepts=["ALPHA", "GAMMA"],
    )


@pytest.mark.parametrize(
    "covers",
    [
        ["region_right", "region_left"],
        ["region_right", "region_mixed"],
        ["region_mixed", "region_none"],
        ["region_right", "region_left", "region_mixed", "region_none"],
    ],
)
def test_merged_question_set_keeps_every_question_of_each_region(
    vocab: Vocabulary, covers: list[str]
) -> None:
    merged = vocab.merged_question_set(covers)

    for region in covers:
        single = vocab.question_set(region)
        assert set(single.finding_concepts) <= set(merged.finding_concepts)
        assert set(single.yes_no_concepts) <= set(merged.yes_no_concepts)
    assert len(merged.finding_concepts) == len(set(merged.finding_concepts))
    assert len(merged.yes_no_concepts) == len(set(merged.yes_no_concepts))
    assert merged.finding_concepts[-1] == "OTHER"


def test_merged_question_set_of_one_region_equals_its_question_set(vocab: Vocabulary) -> None:
    merged = vocab.merged_question_set(["region_mixed"])
    single = vocab.question_set("region_mixed")

    assert merged.regions == ["region_mixed"]
    assert merged.finding_concepts == single.finding_concepts
    assert merged.yes_no_concepts == single.yes_no_concepts


def test_merged_question_set_unknown_region_raises_key_error(vocab: Vocabulary) -> None:
    with pytest.raises(KeyError):
        vocab.merged_question_set(["region_right", "region_nowhere"])


@pytest.mark.parametrize("covers", [[], ["region_right", "region_right"]])
def test_merged_question_set_needs_distinct_regions(vocab: Vocabulary, covers: list[str]) -> None:
    with pytest.raises(ValueError, match="covers"):
        vocab.merged_question_set(covers)


@pytest.mark.integrity
def test_inactive_concepts_never_in_question_sets(vocab: Vocabulary) -> None:
    sets = [vocab.question_set(r) for r in vocab.region_ids()]
    merged = vocab.merged_question_set(vocab.region_ids())

    for qs in [*sets, merged]:
        for concept_id in INACTIVE:
            assert concept_id not in qs.finding_concepts
            assert concept_id not in qs.yes_no_concepts


@pytest.mark.integrity
def test_other_never_a_yes_no_question(vocab: Vocabulary) -> None:
    for region in vocab.region_ids():
        assert "OTHER" not in vocab.question_set(region).yes_no_concepts
