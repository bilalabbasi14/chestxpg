"""The inclusion-flow table (spec v0.7 §8.2; decision 0014): starting count minus removals equals
the final count, asserted."""

import pytest

flow = pytest.importorskip("chestxpg.data.flow")
errors = pytest.importorskip("chestxpg.data.errors")
InclusionFlow = flow.InclusionFlow

pytestmark = pytest.mark.integrity


def _flow() -> "InclusionFlow":
    table = InclusionFlow(start=10, reason="studies in the metadata file")
    table.remove("no_frontal_image", "no PA or AP image", 3)
    table.remove("too_short", "fewer than three words", 2)
    return table


def test_remaining_runs_down_from_the_start() -> None:
    rows = _flow().rows

    assert [(r.step, r.removed, r.remaining) for r in rows] == [
        ("start", 0, 10),
        ("no_frontal_image", 3, 7),
        ("too_short", 2, 5),
    ]


def test_final_is_the_start_minus_the_removals() -> None:
    table = _flow()

    assert table.final == 5
    assert table.start - sum(r.removed for r in table.rows) == table.final


def test_check_accepts_the_right_final_count() -> None:
    _flow().check(5)


@pytest.mark.parametrize("wrong", [0, 4, 6, 10])
def test_check_rejects_any_other_final_count(wrong: int) -> None:
    with pytest.raises(errors.DataIntegrityError, match="flow"):
        _flow().check(wrong)


def test_a_step_with_nothing_removed_is_still_a_row() -> None:
    table = _flow()
    table.remove("no_official_split", "no row in the split file", 0)

    assert table.rows[-1].removed == 0
    assert table.final == 5


@pytest.mark.parametrize("removed", [-1, 6])
def test_impossible_removals_are_rejected(removed: int) -> None:
    with pytest.raises(errors.DataIntegrityError, match="flow"):
        _flow().remove("x", "y", removed)


def test_a_step_name_is_used_once() -> None:
    with pytest.raises(errors.DataIntegrityError, match="flow"):
        _flow().remove("too_short", "again", 1)
