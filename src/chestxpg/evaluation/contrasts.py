"""Paired statistics for per-study differences between arms (spec v0.8 §11.1, §11.3;
pre-registration A-0 v1.0 §7). Standard library only.

- A **percentile bootstrap** over studies: the same seeded resample indices serve every contrast
  on the same study set, so category contrasts share their resamples with the primary one.
- **Bootstrap p-value:** 2 x min(share of resampled means ≤ 0, share ≥ 0), capped at 1.
- **Wilcoxon signed-rank:** zero differences dropped, average ranks for ties, the normal
  approximation with the tie correction and no continuity correction (n is in the hundreds).
- **Holm** adjustment of a family of p-values.
"""

import math
import random
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

ALPHA = 0.05


def resample_indices(n: int, resamples: int, seed: int) -> list[list[int]]:
    """`resamples` lists of n indices drawn with replacement from range(n), seeded."""
    if n < 1 or resamples < 1:
        raise ValueError("need at least one study and one resample")
    rng = random.Random(seed)
    return [[rng.randrange(n) for _ in range(n)] for _ in range(resamples)]


def bootstrap_means(values: Sequence[float], indices: Sequence[Sequence[int]]) -> list[float]:
    """The mean of `values` under each resample; `values` must match the resamples' n."""
    n = len(values)
    if any(len(draw) != n for draw in indices):
        raise ValueError("the resamples were drawn for another number of studies")
    return [math.fsum(values[i] for i in draw) / n for draw in indices]


def percentile_interval(means: Sequence[float], level: float = 0.95) -> tuple[float, float]:
    """The percentile interval of the bootstrap means: the order statistics at
    floor(R·(1-level)/2) and ceil(R·(1+level)/2) - 1 (0-based)."""
    ordered = sorted(means)
    r = len(ordered)
    low = ordered[math.floor(r * (1 - level) / 2)]
    high = ordered[math.ceil(r * (1 + level) / 2) - 1]
    return low, high


def bootstrap_p(means: Sequence[float]) -> float:
    """Two-sided: 2 x min(share ≤ 0, share ≥ 0), capped at 1."""
    r = len(means)
    below = sum(m <= 0 for m in means) / r
    above = sum(m >= 0 for m in means) / r
    return min(1.0, 2 * min(below, above))


def _normal_two_sided(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2))


def wilcoxon(differences: Sequence[float]) -> tuple[int, float]:
    """(number of nonzero differences, two-sided p) of the signed-rank test; p is 1.0 when every
    difference is zero."""
    nonzero = [d for d in differences if d != 0]
    n = len(nonzero)
    if n == 0:
        return 0, 1.0
    order = sorted(range(n), key=lambda i: abs(nonzero[i]))
    ranks = [0.0] * n
    ties = 0.0
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(nonzero[order[j + 1]]) == abs(nonzero[order[i]]):
            j += 1
        average = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = average
        size = j - i + 1
        ties += size**3 - size
        i = j + 1
    w_plus = math.fsum(r for r, d in zip(ranks, nonzero, strict=True) if d > 0)
    mean = n * (n + 1) / 4
    variance = n * (n + 1) * (2 * n + 1) / 24 - ties / 48
    if variance <= 0:
        return n, 1.0
    return n, _normal_two_sided((w_plus - mean) / math.sqrt(variance))


def holm(p_values: Mapping[str, float]) -> dict[str, float]:
    """Holm-adjusted p-values (step-down, monotone, capped at 1)."""
    ordered = sorted(p_values.items(), key=lambda item: item[1])
    m = len(ordered)
    adjusted: dict[str, float] = {}
    running = 0.0
    for k, (name, p) in enumerate(ordered):
        running = max(running, min(1.0, (m - k) * p))
        adjusted[name] = running
    return adjusted


@dataclass(frozen=True)
class Contrast:
    """mean(x - y) over the paired studies, with its bootstrap interval and tests."""

    n: int
    mean: float
    sd: float | None
    ci_low: float
    ci_high: float
    p_bootstrap: float
    wilcoxon_p: float

    @property
    def excludes_zero(self) -> bool:
        return self.ci_high < 0 or self.ci_low > 0

    def as_dict(self) -> dict[str, float | int | None]:
        return {
            "n": self.n,
            "mean": self.mean,
            "sd": self.sd,
            "ci_low": self.ci_low,
            "ci_high": self.ci_high,
            "p_bootstrap": self.p_bootstrap,
            "wilcoxon_p": self.wilcoxon_p,
        }


def paired_studies(x: Mapping[str, float | None], y: Mapping[str, float | None]) -> list[str]:
    """The studies with a value in both, sorted (a fixed order for the resamples)."""
    return sorted(s for s in x.keys() & y.keys() if x[s] is not None and y[s] is not None)


def contrast(
    x: Mapping[str, float | None],
    y: Mapping[str, float | None],
    studies: Sequence[str],
    indices: Sequence[Sequence[int]],
) -> Contrast:
    """x - y on `studies` (each must have both values), with the given resamples."""
    differences = []
    for study in studies:
        a, b = x.get(study), y.get(study)
        if a is None or b is None:
            raise ValueError("a listed study lacks a value")
        differences.append(float(a) - float(b))
    if not differences:
        raise ValueError("no paired study")
    means = bootstrap_means(differences, indices)
    low, high = percentile_interval(means)
    return Contrast(
        n=len(differences),
        mean=math.fsum(differences) / len(differences),
        sd=statistics.stdev(differences) if len(differences) > 1 else None,
        ci_low=low,
        ci_high=high,
        p_bootstrap=bootstrap_p(means),
        wilcoxon_p=wilcoxon(differences)[1],
    )
