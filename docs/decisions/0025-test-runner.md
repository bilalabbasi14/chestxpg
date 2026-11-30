# 0025 — The TEST runner

- **Date:** 2026-11-30
- **Status:** final
- **Spec:** v0.8 §6.1 (R-1a, R-1b, R-1c), §6.2 (static-graph execution), §12.4; pre-registration
  A-0 v1.0 §5 and Appendix A

## Context
The pilot runner (`scripts/run_pilot.py`, decision 0018) refuses CONFIRM and TEST by design.
Under A-0, arms A, B and D run on TEST once each, after the pre-registration is signed, on a
computing setup frozen from the first TEST run to the last. The spec states those conditions;
nothing in the code enforced them for TEST.

## Decision
- **A separate script, `scripts/run_test.py`,** so the pilot runner keeps refusing TEST. It
  reuses the pilot runner's data checks, seed loading, template pins and a new shared
  `run_arm` (the arm-running block of the pilot runner, moved into a function unchanged).
- **One arm per invocation, all TEST studies, in manifest order;** no limit, offset, sample,
  null edit, candidate or template option. Quality flags advisory; caps D 29, B 11.
- **Refused unless:**
  - the commit given with `--preregistration` is an ancestor of the checked-out code, and its
    pre-registration file has at least two signature rows, each signed and dated (ISO date);
  - the working tree is a clean commit (code version neither `-dirty` nor unknown);
  - the seed graph is frozen in the registry and the template sets match their pins;
  - every value in `config/test_setup.yaml` equals the run configuration's (model IDs,
    revisions, dtype, quantisation, token cap and family of every role; the image processor;
    Python, torch, transformers, accelerate and torchxrayvision versions; GPU and CUDA;
    classifier weights and labels; quality-flag mode; OTHER placeholder words), and the set of
    model roles is the same (so no refiner or other extra role);
  - `--out` holds no TEST run of the arm (R-1c).
- **`config/test_setup.yaml`** was generated from the manifest of the last arm-D run with the
  pre-registered setup (POOL, 2026-11-25), not typed by hand.
- **Resume, not rerun:** `--resume <run>` runs only the studies the interrupted run of the same
  arm (and its earlier continuations) did not complete, into `<run>-cont<N>`, whose manifest
  names the run it continues. A study record cut off by the interruption is ignored (the
  study runs again in the continuation; it had no complete output). The setup checks apply as
  for a new run.

## Consequences
- The manifest of every TEST run records `preregistration` (the signed commit) and
  `continues`.
- A continued run's parts are exported separately; joining their report files for scoring is
  added only if a run is ever interrupted.
- A change to any value in `config/test_setup.yaml` after the first TEST run means arm D is
  rerun on TEST under the new setup (R-1b), and is a reported deviation.
