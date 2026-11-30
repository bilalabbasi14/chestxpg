# 0026 — The pre-registered TEST analysis

- **Date:** 2026-11-30
- **Status:** final
- **Spec:** v0.8 §9.3, §10.1, §11.1, §11.3, §11.6; pre-registration A-0 v1.0 §6–§8

## Context
Spec v0.8 §11 was not implemented. The pre-registration fixes the analysis in words; this
records how the code implements it, so the analysis exists, tested, before TEST is scored.

## Decision
- **`chestxpg.evaluation.contrasts`** (standard library only, no new dependency): seeded
  resample indices shared by every contrast on the same study set; percentile intervals at
  order statistics floor(R·0.025) and ceil(R·0.975) − 1; the bootstrap p-value
  2·min(share ≤ 0, share ≥ 0) capped at 1; the Wilcoxon signed-rank test (zeros dropped, average
  ranks, tie-corrected normal approximation, no continuity correction; agrees with SciPy's
  `wilcoxon(zero_method="wilcox", correction=False, method="approx")` to 2e-16 on 200 random
  sets); Holm adjustment.
- **`scripts/analyse_test.py`** applies the pre-registered rules: primary D − B on
  complete-case GREEN studies; robustness rule (CheXbert lower, RadGraph F1 higher; CheXbert
  only when RadGraph is absent); trade-off over GREEN (a)–(d) with Holm and the H2 #2 pattern;
  matched calls (gap > 10%, ≤ 1 call, ≥ 50 studies, "disappears" as pre-registered); arm A
  descriptive; unparsed GREEN as missing, with the mean-imputed sensitivity when more than 5% of
  pairs are lost; strata from the manifest's `stratum` column; lexicon-swap per evaluator.
  Defaults: 10,000 resamples, seed 20261130.
- Simulated scores are refused. The output is one JSON file of aggregates, outside the
  repository, never overwritten; the screen shows aggregates only.

## Consequences
- If this code and the pre-registration disagree, the pre-registration governs and the
  difference is reported (pre-registration §7.8). The commit used for scoring goes in the run
  register before TEST is scored.
- The same functions can serve any later paired analysis; the gate's own vector code
  (`evaluation.gate`) is unchanged.
