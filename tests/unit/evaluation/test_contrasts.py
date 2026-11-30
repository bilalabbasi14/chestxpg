"""Paired statistics (spec v0.8 §11.1, §11.3; pre-registration A-0 v1.0 §7): bootstrap,
Wilcoxon signed-rank and Holm, against hand-computed values."""

import math

import pytest

from chestxpg.evaluation.contrasts import (
    bootstrap_means,
    bootstrap_p,
    contrast,
    holm,
    paired_studies,
    percentile_interval,
    resample_indices,
    wilcoxon,
)


def test_resamples_are_seeded_and_sized() -> None:
    a = resample_indices(5, 3, seed=1)
    assert a == resample_indices(5, 3, seed=1)
    assert a != resample_indices(5, 3, seed=2)
    assert len(a) == 3 and all(len(draw) == 5 and set(draw) <= set(range(5)) for draw in a)
    with pytest.raises(ValueError):
        resample_indices(0, 3, seed=1)


def test_bootstrap_of_a_constant_difference() -> None:
    means = bootstrap_means([2.0, 2.0, 2.0], resample_indices(3, 200, seed=0))
    assert percentile_interval(means) == (2.0, 2.0)
    assert bootstrap_p(means) == 0.0
    zeros = bootstrap_means([0.0, 0.0], resample_indices(2, 50, seed=0))
    assert bootstrap_p(zeros) == 1.0


def test_percentile_interval_order_statistics() -> None:
    means = [float(i) for i in range(1000)]  # R = 1000: positions 25 and 974
    assert percentile_interval(means) == (25.0, 974.0)


def test_bootstrap_needs_matching_resamples() -> None:
    with pytest.raises(ValueError):
        bootstrap_means([1.0, 2.0], resample_indices(3, 2, seed=0))


def test_wilcoxon_hand_computed() -> None:
    # all five positive: W+ = 15, mean 7.5, variance 5·6·11/24 = 13.75
    n, p = wilcoxon([1, 2, 3, 4, 5])
    z = 7.5 / math.sqrt(13.75)
    assert n == 5
    assert p == pytest.approx(math.erfc(z / math.sqrt(2)))
    assert p == pytest.approx(0.0431, abs=1e-4)


def test_wilcoxon_drops_zeros_and_handles_ties() -> None:
    # nonzero: 1, -1, 2 -> ranks 1.5, 1.5, 3; W+ = 4.5; n 3, mean 3;
    # variance 3·4·7/24 - (2³-2)/48 = 3.5 - 0.125
    n, p = wilcoxon([0, 1, -1, 2, 0])
    assert n == 3
    z = 1.5 / math.sqrt(3.5 - 0.125)
    assert p == pytest.approx(math.erfc(z / math.sqrt(2)))
    assert wilcoxon([0, 0]) == (0, 1.0)


def test_wilcoxon_is_symmetric() -> None:
    assert wilcoxon([1, 2, -3, 4])[1] == pytest.approx(wilcoxon([-1, -2, 3, -4])[1])


def test_holm() -> None:
    adjusted = holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adjusted == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})
    assert holm({"x": 0.6, "y": 0.7}) == {"x": 1.0, "y": 1.0}


def test_contrast_on_paired_studies() -> None:
    x = {"s1": 3, "s2": 1, "s3": 2, "s4": None}
    y = {"s1": 1, "s2": 1, "s3": 0, "s5": 4}
    studies = paired_studies(x, y)
    assert studies == ["s1", "s2", "s3"]
    result = contrast(x, y, studies, resample_indices(3, 1000, seed=20261130))
    assert result.n == 3
    assert result.mean == pytest.approx(4 / 3)
    assert result.ci_low <= result.mean <= result.ci_high
    assert result.ci_low >= 0  # every difference is ≥ 0
    assert result.as_dict()["n"] == 3
    with pytest.raises(ValueError):
        contrast(x, y, ["s4"], resample_indices(1, 10, seed=0))
