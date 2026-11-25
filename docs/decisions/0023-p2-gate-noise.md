# 0023 — P2 gate noise: null edits and the false-accept curve

- **Date:** 2026-11-25
- **Status:** final for P2
- **Spec:** v0.8 §7.5 (strict acceptance gate), §12.2 (compute cut 2), §14 M6 (P2),
  §20 #11 (margin m, false-accept target), #49 (compute cuts)

## Context
§7.5 sets the margin m in P2 so that the null-edit false-accept rate is at most 5%, and cut 2
must be decided before P2 so P2 calibrates the gate as it will run. The spec does not define
the null edits, the sample or how the curve is computed. Researcher decision 2026-11-25
(P2-design) settled them.

## Decision
- **Null edits** (`config/p2/null_edits.yaml`): ten rewordings, same meaning, of the one edge
  text the guidance reads in practice (`decide_heart -> second_read_heart`, guidance and
  pitfalls), written before any P2 result. `scripts/run_pilot.py --null-edit N` runs seed-v1
  with edit N in memory as graph `seed-v1-null<N>` (parent seed-v1), validated (B8 lints the
  new text); the manifest records the edit and the file's hash.
- **Sample:** `--split POOL --sample p2` runs a POOL draw (`manifest_p2.csv`: 800 studies, one
  per patient, seed 1; decision 0014 amendment 2026-11-25).
- **Only the guided studies are rerun:** `--guided-of <seed-v1 run>` runs only the studies in
  which that run made a guidance call. The edited text is read only by guidance calls, so every
  other study's outputs are the incumbent's, unchanged (determinism 20/20, decision 0018); this
  is exact, not an approximation.
- **The gate** (`scripts/p2_gate_noise.py`), criterion 1 with cut 2: per VAL draw of 400
  studies from the sample in random order, the screen rejects unless the first 100 have mean
  d < 0; otherwise the one-sided 95% percentile paired-bootstrap upper bound U of mean(d)
  (2,000 resamples) must be below -m. d is CheXbert's primary-rule errors (edit minus
  incumbent), 0 where the edit did not run. The bootstrap resamples the nonzero differences
  only (a binomial count, then uniform picks), the same distribution at a fraction of the cost.
  Guards and the cost criterion are left out (§20 #11's τ_c is open; leaving them out can only
  overstate false accepts).
- **Result:** the false-accept rate for m = 0.00 ... 0.30 with Wilson intervals, 1,000 draws
  per edit, the smallest m with a rate of at most 0.05, and RQ1 not testable if that m exceeds
  0.10 errors per study. Seeded throughout.

## Alternatives considered
- **Rerunning every study for every edit** — five times the GPU time for byte-identical outputs.
- **A normal approximation of the bound** — the gate's rule is the percentile bootstrap.
- **numpy** — not a dependency of the default environment; the sparse resampling needs none.

## Consequences
- Draws of 400 from 800 overlap heavily, so the draw-to-draw spread is understated; stated as a
  limitation. A larger sample would reduce it.
- The guards (criterion 2) get their τ_c at M6/M8; the m chosen here stays conservative.

**Tests:** `tests/integration/test_p2_gate_noise.py`, `tests/integration/test_run_pilot.py`.
