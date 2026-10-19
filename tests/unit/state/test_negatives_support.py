"""Stateable negatives (decision 0005 writer rule; 0010 quality-flag rule), support
attributes and report versions (spec §4.1, §4.5; decision 0010)."""

import pytest

from chestxpg.enums import Assertion, RegionStatus, Side
from chestxpg.state import (
    DropReason,
    Report,
    State,
    Support,
    SupportSource,
    stateable_negatives,
)
from chestxpg.vocab import Vocabulary
from tests.unit.state.conftest import answer, make_state, read_all, record

A = Assertion
# fixture yes/no askers: ALPHA in region_right, region_left; GAMMA in region_right,
# region_left and region_mixed; EPSILON in region_none


def _concepts(state: State, vocab: Vocabulary) -> list[str]:
    return [n.concept for n in stateable_negatives(state, vocab)]


@pytest.mark.integrity
def test_every_asker_absent_gives_one_negative_per_concept(vocab: Vocabulary) -> None:
    negatives = stateable_negatives(read_all(vocab), vocab)

    assert [n.concept for n in negatives] == ["ALPHA", "GAMMA", "EPSILON"]
    gamma = next(n for n in negatives if n.concept == "GAMMA")
    assert len(gamma.entry_ids) == 3  # three askers, three absents, one negative
    assert len(set(gamma.entry_ids)) == 3


@pytest.mark.integrity
@pytest.mark.parametrize("assertion", [A.PRESENT_DEFINITE, A.PRESENT_PROBABLE, A.INDETERMINATE])
def test_a_present_or_indeterminate_entry_anywhere_blocks_the_negative(
    vocab: Vocabulary, assertion: Assertion
) -> None:
    state = read_all(vocab)
    state = record(
        vocab,
        state,
        ["region_right"],
        [answer("region_right", "GAMMA", assertion, Side.RIGHT)],
        call_id="c2",
    ).state

    assert "GAMMA" not in _concepts(state, vocab)
    assert "ALPHA" in _concepts(state, vocab)


@pytest.mark.integrity
def test_an_unanswered_asker_blocks_the_negative(vocab: Vocabulary) -> None:
    state = read_all(vocab, skip=frozenset({("region_mixed", "GAMMA")}))

    assert "GAMMA" not in _concepts(state, vocab)


@pytest.mark.integrity
def test_a_not_assessed_asker_blocks_the_negative(vocab: Vocabulary) -> None:
    state = read_all(vocab)
    mixed = state.regions["region_mixed"]
    state.regions = {
        **state.regions,
        "region_mixed": mixed.model_copy(update={"status": RegionStatus.NOT_ASSESSED}),
    }

    assert "GAMMA" not in _concepts(state, vocab)


@pytest.mark.integrity
def test_a_missing_asker_region_blocks_the_negative(vocab: Vocabulary) -> None:
    state = read_all(vocab)
    state.regions = {r: s for r, s in state.regions.items() if r != "region_none"}
    state.evidence = [e for e in state.evidence if e.region != "region_none"]

    assert "EPSILON" not in _concepts(state, vocab)


@pytest.mark.integrity
def test_a_quality_flagged_asker_blocks_the_negative(vocab: Vocabulary) -> None:
    """0010 answer 5: absent stays absent in a flagged region but is not writable."""
    state = read_all(vocab)
    state.quality.flags = ["region_mixed"]

    assert "GAMMA" not in _concepts(state, vocab)  # asked in region_mixed
    assert "ALPHA" in _concepts(state, vocab)  # not asked there
    assert all(e.assertion is A.ABSENT for e in state.evidence)  # entries unchanged


def test_no_negatives_without_regions(vocab: Vocabulary) -> None:
    assert stateable_negatives(make_state(regions={}), vocab) == []


def test_support_carries_the_reads_assertion_side_and_call() -> None:
    support = Support(
        source=SupportSource.VLM_CROP,
        agrees=False,
        assertion=A.PRESENT_DEFINITE,
        side=Side.LEFT,
        call_id="c9",
    )

    assert (support.assertion, support.side, support.call_id) == (A.PRESENT_DEFINITE, "left", "c9")
    assert Support(source=SupportSource.CLASSIFIER, agrees=True).assertion is None


def test_report_versions_default_empty() -> None:
    state = make_state()
    state.report_versions = [Report(text="a", version=1)]

    assert make_state().report_versions == []
    assert state.report_versions[0].version == 1


def test_attribute_invalid_drop_reason() -> None:
    assert DropReason.ATTRIBUTE_INVALID.value == "attribute_invalid"
