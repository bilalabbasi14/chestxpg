# 0018 — The P0 runner and the run environment in the manifest

- **Date:** 2026-11-16
- **Status:** draft
- **Spec:** v0.7 §6 steps 1 and 3, §9.1, §12.1, §12.3, §12.4, §14 M2 (P0); v0.7.3 §2.3

## Context
P0 (spec §14 M2) runs arm A and the seed graph on 50 PILOT studies. It measures the cost, the
parse failures, σ_d and the guidance and `budget_floor` rates, and it sets the integer call cap.
It also includes the determinism check (§6 step 3): rerun 20 PILOT studies and compare the
outputs at temperature 0.

The smoke script runs only public images with a smoke-only cap. Nothing read a split manifest's
studies and their images, and nothing compared a rerun with an earlier run. The run manifest
recorded each model's pin, dtype and implementation, but not the machine.

## Decision

### `scripts/run_pilot.py`
**What it runs:**
- **Studies:** those of one split manifest from `prepare_data.py`, in manifest order, the first
  `--limit` of them.
- **Arms:** arm D (the registered seed graph) and arm A (the single pass), both by default, or
  one with `--arms`.
- **Templates:** the draft template set, or another set with `--templates`. The placeholder set
  is refused, as everywhere outside the smoke script.
- **The cap:** `--max-calls`, an integer, is required. The seed runs on an in-memory copy with
  that cap and must pass the validator, so a cap below the seed's B5 worst case (30 calls) is
  refused with that number. The seed's recorded reserve, 16, is kept.

**Splits:**
- PILOT is the default, and POOL is allowed.
- CONFIRM and TEST are refused. The seed graph and the template set are drafts, and a run never
  uses a non-frozen graph there (§6 step 1).
- DEV, VAL and SMOKE have no manifest.

**Data:**
- **The directories:** the manifest directory and the MIMIC-CXR-JPG directory come from
  `--manifest-dir` and `--jpg-dir`, or `CHESTXPG_MANIFEST_DIR` (new) and `CHESTXPG_JPG_DIR`
  (as for `prepare_data.py`).
- **The key:** the study-hash key comes from `CHESTXPG_HASH_KEY` or `.chestxpg-hash-key`; the
  public test key is refused.
- **Checks:** every manifest row's hash is checked against the key before any image is read.
- **Identifiers in the logs:** a study is known only by its keyed hash. An image is known only
  by the SHA-256 of its file (`ImageStore.from_files`, which reads only the selected studies'
  files).
- **The manifest reader:** `read_manifest` now gives each row's `dicom_id` and `image_path`, and
  checks the image path against the documented layout, as it did the report path.

**Output:**
- **Where:** the logs go under `--out`, which must be outside the repository. The smoke
  script's exception for `runs/` does not apply, since these logs hold raw model outputs about
  credentialed images.
- **Run directories:** `<split>-D-<stamp>`, `<split>-A-<stamp>` and
  `<split>-D-determinism-<stamp>`.
- **What it prints:** counts and timings only. For each arm: studies, parse failures per node,
  failure records by code, calls per study, seconds per call; then the peak GPU memory. It never
  prints report text, IDs, hashes or paths.
- **The run manifest's config** holds:
  - the backends' description (below);
  - `max_calls`;
  - `data`: the manifest file's name and SHA-256, the number of studies and the hash scheme;
  - the code version (`git describe`).

**`--determinism`:**
- **What it reruns:** arm D, on studies of an earlier arm-D run of this script: those listed in
  `--studies` (study hashes, one per line), else the earlier run's first `--limit`, else all.
- **What it refuses:**
  - other arms;
  - a listed study that is not in the earlier run, or not in the manifest;
  - an earlier run with another setup, checked against its manifest before anything runs: the
    graph hash (so the cap too), the vocabulary hash, the split, `max_calls`, the template set,
    and each role's family, model ID, revision, dtype, quantisation and token cap.
- **What it compares:** each study's fingerprint (`tracing.fingerprints`) in both runs. That is
  the SHA-256 of three canonical-JSON parts:
  - the final report;
  - the evidence record;
  - the calls in logged order: node, step, attempt, call ID, template, input hash, raw and
    parsed output, status.

  Timestamps, the run ID, latencies, GPU seconds and token counts are left out, since a rerun
  cannot reproduce them.
- **What it prints:** only `determinism: <k> of <n> studies identical (<share>)`. The rerun's
  logs stay next to the earlier run, so a difference can be inspected.

### The run environment in the manifest
`ModelBackends.manifest_config()` adds:
- **`environment`**, for the machine:
  - the Python version;
  - the torch, transformers and accelerate versions;
  - CUDA: the version torch was built for, and the driver and the CUDA version it supports;
  - the GPUs (name and memory in GiB) and their count.
- **`device_map` for every role's model:** where each part was placed, with a GPU named as
  torch names it (`cuda:0`).

dtype and the image processor were already recorded, in each model's description and the VLM's
entry (decision 0017 amendment 2026-11-13).
- **Where the values come from:** the transformers engine fills them in
  (`models.environment`).
  - **The driver:** torch reports only the CUDA version it was built for, so the driver and its
    CUDA version come from `nvidia-smi`. Without `nvidia-smi` both are null, never a guess.
  - **The device map:** accelerate's `hf_device_map`, or `{"": <device>}` for a model on one
    device.
- **Every run that builds the backends records it,** the smoke runs too.

## Alternatives considered
- **A `--split` that allows CONFIRM and TEST:** rejected (§6 step 1). The graph is a draft, and
  running it on TEST before freezing would also spend the held-out data.
- **Comparing reruns by report text alone:** rejected. The spec asks for identical outputs, and
  the evidence and the raw calls show where two runs diverge before the report does.
- **Recording the driver from torch:** not possible. torch gives the build's CUDA version only.
- **Letting `ImageStore.from_directory` read the JPG tree:** rejected. It would hash every image
  of MIMIC-CXR-JPG to find a few.

## Consequences
- **Running P0:** `run_pilot.py --max-calls <cap> --limit 50` on PILOT, then `--determinism
  <run> --limit 20`. The cap is chosen from P0 so that advised options stay admissible (§14
  M2), and is then written into the seed when it is frozen.
- **CONFIRM and TEST:** a frozen-graph runner (B2.14) is still to come. This script refuses
  both.
- **Tests:** synthetic data only. They use the M0 pipeline's synthetic MIMIC-CXR fixture, with
  made-up image bytes and a made-up key, and scripted backends.
  - `tests/integration/test_run_pilot.py`
  - `tests/unit/tracing/test_fingerprints.py`
  - `tests/unit/models/test_environment.py`, `test_build.py`, `test_images.py`
  - `tests/unit/data/test_references.py`
  - `tests/integration/test_real_models.py` (marked `gpu`)

## Amendments

### 2026-11-17 — The classifier library's version (decision 0019)
The environment record's packages include `torchxrayvision`.

### 2026-11-19 — The seed's worst case is 29 (researcher decision)
`--max-calls` must be at least 29, the seed's worst case now that FINAL_CHECK makes no model
call.

**Tests:** `tests/integration/test_run_pilot.py`.

### 2026-11-20 — `--quality-flags`, advisory by default (researcher decision)
`run_pilot.py` runs arm D with QUALITY_CHECK's region flags advisory: logged
`quality_flag_not_applied` and not applied (decision 0010, amendment 2026-11-20).
- **`--quality-flags hedge`** applies them as the spec has it.
- **The manifests** of both arms record `quality_flags`.
- **The determinism check** compares the mode too. An earlier run that recorded none
  predates the option and applied its flags, so it counts as `hedge`, and only a `hedge`
  rerun matches it.

**Tests:** `tests/integration/test_run_pilot.py`:
- advisory by default, and recorded;
- hedge applies the flags;
- an unknown mode is refused;
- a rerun with another mode is refused;
- a run that recorded none counts as hedge.

### 2026-11-23 — The seed's worst case is 28 (researcher decision)
`--max-calls` must be at least 28, the seed's worst case now that VERIFY_EVIDENCE makes no model
call (decision 0010, amendment 2026-11-23). P0 ran with 29, which stays the chosen cap.

**Tests:** `tests/integration/test_run_pilot.py`.

### 2026-11-23 — `--offset` (task 3d)
`--offset N` skips the first N studies of the manifest before `--limit`, so `--offset 50 --limit
50` runs PILOT 51-100, the round's check run (researcher decision 2026-11-23). Both arms run the
same studies. An offset at or past the manifest's size is refused, and so is `--offset` with
`--determinism`, which reruns the earlier run's studies. The run manifest's `data` records
`offset` when one is given, and nothing otherwise.

**Tests:** `tests/integration/test_run_pilot.py`.

### Amendment 2026-11-25 (M3): the runner uses the frozen seed and template set

- **Seed.** Arm D runs `seed-v1` (decision 0012 amendment 2026-11-25) with its own cap 29;
  `--max-calls` is optional and, if given, must equal it. A draft seed would still need
  `--max-calls`, at least its worst case. The manifest records the cap the graph has.
- **Templates.** The default is the set frozen at M3 (`config/templates/frozen.yaml`); it is
  refused if its hash differs from the pin; `templates_frozen` is recorded. `--templates` can
  name another set for a pilot, recorded as not frozen.
- **Splits.** CONFIRM and TEST stay refused: this is the pilot runner, and those runs come only
  after pre-registration (spec v0.8 R-1a).

**Tests:** `tests/integration/test_run_pilot.py`.

## Amendment 2026-11-30: the arm-running block shared with the TEST runner
The block that runs one arm (D, A or B) moved unchanged into `run_arm`, which
`scripts/run_test.py` also calls (decision 0025). The pilot runner still refuses CONFIRM and
TEST.
