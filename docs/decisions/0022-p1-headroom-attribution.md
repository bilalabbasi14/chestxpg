# 0022 — P1 headroom: probe-based attribution of arm D's errors

- **Date:** 2026-11-25
- **Status:** final for P1
- **Spec:** v0.8 §10.5 (probe-based error attribution), §14 M5 (P1), §20 #15 (headroom
  threshold), B2.12 (PROBE temperature and per-study seed)

## Context
§10.5 defines the four categories and notes that "the attribution procedure itself is not
built"; B2.12 leaves the PROBE's per-study seed open. Researcher decision 2026-11-25
(P1-design) fixed the error definition, the threshold and the studies.

## Decision
`scripts/headroom_probes.py`:
- **Errors**, per study and active concept with a CheXpert label: arm D asserts a concept when
  its final evidence holds it present or indeterminate (the gate's "uncertain = asserted"); the
  reference names it when the CheXpert label is positive or uncertain. False finding: asserted,
  not named; missed finding: named, not asserted.
- **Probes**: k = 5 calls of the in-pipeline PROBE request (`probe:<concept>`, the frozen
  template set checked against its pin, `targeted_answer_v2`, full image) at the PROBE
  temperature 0.7. **Seed (B2.12):** each call's seed is the first four bytes of
  SHA-256("<study hash>:<concept>:<probe number>"), so the probes are reproducible per study.
- **Categories** (§10.5): indeterminate with 2 or more unusable answers; uncertain when the
  reference is uncertain or the answers split; procedural with at least 4 of 5 right (the
  reference's polarity); perception with at least 4 of 5 wrong (arm D's). Indeterminate answers
  are neither right nor wrong.
- **Headroom**: procedural share of all errors, Wilson 95% interval, against 0.30; the interval
  is reported as above, below or spanning the threshold.
- Probe calls are logged outside the repository; the script prints counts only.
- `chestxpg.executor.runners` exports `PROBE_AGREEMENT`, `PROBE_TEMPERATURE`,
  `TARGETED_SCHEMA` and `TARGETED_SCHEMA_ID` (additive), so P1 asks the PROBE's own request.

## Alternatives considered
- **Zoomed probes** — not required by §10.5; would double the calls.
- **A random seed per run** — not reproducible.
- **Indeterminate answers counted as right for missed findings** — would inflate the
  procedural share.

## Consequences
- The in-pipeline `ProbeRunner` still samples without a seed; evolution (M7) uses the same seed
  rule when a PROBE enters a graph.

**Tests:** `tests/integration/test_headroom_probes.py`.

### Amendment 2026-11-25: the true-positive control

Researcher decision 2026-11-25 (P1-control), fixed before its result: `--control` runs the same
probes on arm D's true positives (asserted, CheXpert label positive; uncertain labels left
out). Confirmed: present in at least 4 of 5; rejected: absent in at least 4 of 5; indeterminate
with 2 or more unusable answers; split otherwise. The confirmation rate is reported with its
Wilson interval; below 0.50 the probe does not discriminate and P1 is not accepted as it stands.
Why: a probe biased towards "absent" would make false findings look procedural and misses look
perceptual, the pattern P1 showed.

## Amendment 2026-11-30: TEST and a seeded sample (A-0)
Under A-0, the pre-registered headroom analysis (pre-registration A-0 v1.0 §9 item 7) runs this
procedure, unchanged, on arm D's TEST run: `--split TEST` (PILOT stays the default; no other
split) and `--sample 100`, a seeded random sample of the errors (each ranked by the SHA-256 of
the seed 20261130, study hash, concept and kind; the lowest N kept in their original order).
Errors are still defined against the CheXpert label file, never against evaluator scores. The
summary records the split, how many errors were found and the sample. Exploratory: nothing is
tuned on it.
