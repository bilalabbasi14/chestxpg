# ChestXPG — graph core

Research code for a procedure-guided chest X-ray findings pipeline: a fixed vision-language
model is steered through a **procedural graph** (region reads, triggered and advised checks,
evidence verification, code-rendered report and a final check), adapted from Procedural
Graphs (PG). This repository holds the deterministic core (the vocabulary, the graph schema
and validator, the condition language, the evidence record, the executor, run logging and
graph rendering), the MIMIC-CXR data pipeline, the evaluators, and real model backends behind
the backend protocols.

> **Research use only.** This is not a medical device and must not be used for diagnosis or
> any clinical decision. The repository contains no patient data, no images and no model
> weights. Real models and evaluators are optional extras loaded from local, pinned copies;
> tests and CI use stub or scripted implementations only.

The design is in [`docs/spec/methodology_spec_v0.8.md`](docs/spec/methodology_spec_v0.8.md).
[`docs/spec/methodology_spec_v0.6.md`](docs/spec/methodology_spec_v0.6.md) is kept as the
frozen baseline that decision records 0001–0013 cite. Both are read-only and checked against
`docs/spec/SHA256SUMS`; implementation choices are recorded in
[`docs/decisions/`](docs/decisions/). Everything here is a **draft**: the vocabulary is not
frozen, the seed graph is `seed-v0-draft`, and the call cap is set from the P0 pilot.

## Architecture

```
src/chestxpg/
  enums.py      spec enums shared by all modules (decision 0001)
  vocab/        load and validate the vocabulary YAML; region question sets, output schemas, hash
  graph/        graph models (schema 1.1), canonical load/save and hash, graph registry
  conditions/   restricted predicate language for edge conditions: parse and evaluate
  validation/   invariants I1–I4, structural checks B1–B9, template manifest loader
  state/        study state, evidence entries, hard rules R1–R7
  backends/     model protocols, Phase 0 stubs, scripted backends
  tracing/      JSONL per-call / per-study / per-decision logs, run manifest, process measures
  executor/     execute(): control loop, DECIDE two-step, budget reserve, failure handling,
                node runners
  data/         M0 pipeline for MIMIC-CXR: readers, frontal choice, Findings, strata, splits,
                inclusion flow, manifests
  evaluation/   M1 evaluators: CheXbert gate scoring and paired vectors, RadGraph F1, GREEN
                significant-error counts, CheXbert strata, checkpoint pins (stub models only)
  models/       real VLM (Qwen2.5-VL, MedGemma) and text-model backends behind the backend
                protocols: pinned configurations, template sets, crops, per-call metadata
  arms/         arm A, the single pass, and its graph-less run logs
  viz/          graph -> Markdown/Mermaid, trace overlay, structural diff
  webapi/       read-only reviewer API (FastAPI) over the registry, validator and run logs
graphs/         graph registry (`_index.json`, one canonical JSON per graph), the template
                manifest (`templates.txt`) and the arm template manifest (`arm_templates.txt`)
config/         draft classifier label -> concept table; CheXbert's output heads; an example
                model configuration; the draft prompt template set v0.1, its region-read
                variants V1-V4 and the smoke-test placeholder templates
scripts/        seed-graph builder, demo run, data preparation, report exports and scoring,
                model smoke test, spec checksums
webapp/         reviewer web app (React, TypeScript, Vite) over the reviewer API
```

Modules import in one direction only (decision 0002):

```
enums ← state ← backends ← tracing ← executor
enums ← vocab ← conditions, data
vocab, data, tracing, arms ← evaluation
backends, executor, tracing ← models          (models and evaluation never import each other)
backends, tracing ← arms
graph ← validation, viz
executor ← graph, vocab, state, backends, tracing
webapi ← every module above (nothing imports webapi)
```

## Install and test

Python 3.11 and [uv](https://docs.astral.sh/uv/) are required.

```sh
uv sync                                   # install from uv.lock
uv run pytest                             # all tests
uv run pytest -m integrity                # research-integrity tests only
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run python scripts/spec_checksums.py --check
```

## Validate and render a graph

There is no validation command line; validate from Python with the real vocabulary and the
template manifest:

```python
from pathlib import Path

from chestxpg.graph.registry import GraphRegistry
from chestxpg.validation import load_template_ids, validate
from chestxpg.vocab import load_vocabulary

graph = GraphRegistry(Path("graphs")).get("seed-v0-draft")
vocabulary = load_vocabulary(Path("docs/spec/vocab_v0.3.yaml"))
result = validate(graph, vocabulary, load_template_ids(Path("graphs/templates.txt")))
for failure in result.failed:
    print(failure.check.value, failure.message)
```

The seed graph fails only B5 until P0 sets the call cap (decision 0012).

Render a graph as Markdown with a Mermaid diagram, optionally with one study's path from a
run directory, or diff two graphs:

```sh
uv run python -m chestxpg.viz graphs/seed-v0-draft.json --out build/seed-v0-draft.md
uv run python -m chestxpg.viz graphs/seed-v0-draft.json --trace runs/<run> --study <hash> --out trace.md
uv run python -m chestxpg.viz diff old.json new.json --out diff.md
```

Summarise a run directory's process measures:

```sh
uv run python -m chestxpg.tracing summarize runs/<run> --vocab docs/spec/vocab_v0.3.yaml
```

The seed graph is built by `scripts/build_seed_graph.py`; review changes in the builder, not
the JSON.

## Demo run

```sh
uv run python scripts/demo_run.py                # writes runs/demo-<timestamp>/
uv run python scripts/demo_run.py --out <dir> --code-version <id>
```

The demo runs five scripted studies through `seed-v0-draft` (normal; left effusion
indeterminate; pneumothorax with unspecified side; right consolidation indeterminate;
probable cardiomegaly) and writes the run logs, `summary.md` / `summary.json`, the rendered
graph, one trace overlay and one report per study, and a README.

It is a **SIMULATED** run: all model outputs are scripted, the call cap (33) is a demo-only
value on an in-memory copy of the graph, and no real images or models are used. It
demonstrates the procedure and the logging, **not results**. The manifest records
`backend_kind: scripted` and every summary of such a run is headed
**SIMULATED (scripted backends)**.

## Prepare the data (M0)

`scripts/prepare_data.py` builds the split manifests for MIMIC-CXR (decision 0014). It has only
been run on synthetic data so far.

```sh
uv run python scripts/prepare_data.py --jpg-dir <dir> --reports-dir <dir> --out <dir> --seed <int>
```

| Argument | Environment variable | Holds |
|---|---|---|
| `--jpg-dir` | `CHESTXPG_JPG_DIR` | MIMIC-CXR-JPG: `mimic-cxr-2.0.0-metadata.csv.gz`, `mimic-cxr-2.0.0-split.csv.gz`, `mimic-cxr-2.0.0-chexpert.csv.gz` |
| `--reports-dir` | `CHESTXPG_REPORTS_DIR` | MIMIC-CXR: `cxr-study-list.csv.gz` and the reports under `files/` |

**The study-hash key.** Study IDs are hashed with HMAC-SHA256 and a secret key, read from the
environment variable `CHESTXPG_HASH_KEY` or from the git-ignored file `.chestxpg-hash-key` at the
repository root. Without a key the script stops. To make one, from the repository root:

```sh
uv run python -c "import pathlib, secrets; pathlib.Path('.chestxpg-hash-key').write_text(secrets.token_hex(32))"
```

Keep it safe, and keep it: another key gives every study another hash. Tests and the demo run use
the fixed test key `chestxpg-test-key-not-secret`, so their hashes are the same on every machine.
That key is public, so the script refuses it.

The script refuses an output directory inside the repository, because the manifests hold dataset
IDs. It writes one manifest per split, the inclusion-flow table, the image download lists (paths
relative to the JPG directory, for `wget -i <list> --base=<MIMIC-CXR-JPG root URL>`) and a metadata
file with the seed and all hashes. It prints only counts and file hashes, and it never overwrites
existing outputs.

## Score reports (M1)

Scoring compares each arm's generated Findings with the reference Findings, using the CheXbert
gate counts, RadGraph F1 and GREEN significant-error counts (decision 0015). It has run only on
synthetic text, with stub models or tiny random models: no real checkpoint has been loaded yet.

**1. Export the inputs.** Both commands write report files (JSON Lines keyed by study hash,
with a header line), refuse a path inside the repository, never overwrite and print counts only.

```sh
# one run's final reports, labelled machine-generated (B2.16); the header names the arm
uv run python scripts/export_reports.py --run runs/<run id> --out <dir>/generated_D.jsonl
# the reference Findings of one split manifest (same key as prepare_data.py); --offset N and
# --limit M keep the M studies after the first N, the ones run_pilot.py --offset N --limit M
# runs, so that both sides hold the same
uv run python scripts/export_references.py --manifest <dir>/manifest_test.csv \
    --reports-dir <dir> --out <dir>/reference.jsonl [--offset N] [--limit M]
```

**2. Install the evaluators' dependencies** in their own environment (an optional extra, never
installed by CI; it cannot share an environment with the `models` extra, see below):
`UV_PROJECT_ENVIRONMENT=.venv-evaluators uv sync --extra evaluators` (torch 2.5.1, transformers
4.40.0 and GREEN's own package at a pinned commit), then run the scoring commands with the same
variable set. The models load from local copies only; nothing is downloaded.

**3. Score**, once for all arms:

```sh
uv run python scripts/score_reports.py \
    --generated <dir>/generated_D.jsonl --generated <dir>/generated_F1.jsonl \
    --reference <dir>/reference.jsonl --out <dir>/scores --evaluators chexbert,green \
    --chexbert-checkpoint <chexbert.pth> --chexbert-revision <rev> --chexbert-sha256 <hex> \
    --chexbert-bert-dir <bert-base-uncased> --chexbert-bert-revision <rev> \
    --chexbert-bert-sha256 <hex> \
    --green-model <GREEN-RadLlama2-7b> --green-revision <rev> --green-sha256 <hex>
```

Every model file is checked against its revision and SHA-256 before anything loads; a model
directory is hashed over its files. CheXbert reads its output heads from `config/chexbert.yaml`.
The gate's labels, assertion rules, label family and strata labels come from the vocabulary.
RadGraph's source is the PhysioNet RadGraph 1.0.0 release (credentialed, local only); its
inference is not decided yet, so leave `radgraph` out of `--evaluators` for now.

The script writes `scores.jsonl` (per study, arm and evaluator, with the evaluator's name,
version and checkpoint hash) and `summary.json` (counts per arm; GREEN's unparsed rate per arm
and the number of complete-case studies, parsed in every arm, which the primary analysis uses;
pins and hashes) to a directory outside the repository, and prints counts only.

Real-model tests are marked `gpu` and skipped unless pytest runs with `--gpu` (see
`tests/integration/test_real_evaluators.py` for the local paths they need).

## Run real models (M2)

The VLM and text-model backends (decision 0016) need the `models` extra, in an environment of
their own: Qwen2.5-VL and MedGemma need a recent transformers, which GREEN's pinned one is not.
uv refuses to install both extras together.

```sh
UV_PROJECT_ENVIRONMENT=.venv-models uv sync --extra models    # torch 2.9.1, transformers 4.57.6,
                                                              # accelerate, Pillow, torchvision
```

(PowerShell: `$env:UV_PROJECT_ENVIRONMENT = ".venv-models"` first.) Copy
`config/models.example.yaml`, which pins MedGemma-4B, the PILOT's VLM, and Qwen2.5-VL-7B-Instruct
by commit, and set the paths of your local copies; a model without a path downloads its pinned revision at run
time. Each text role (guidance, controller, verifier) names its model: the VLM in
text mode or a separate one. Each role is recorded separately in the run manifest. No model
writes or checks the report: GENERATE_REPORT renders it and FINAL_CHECK checks it, in code.

**The second-read classifier** (decision 0019) is TorchXRayVision 1.5.7 with the
`densenet121-res224-all` weights, set in the configuration's `classifier` section. Download its
weights file once into `weights_dir` (the example names the file and its release URL). The
backend loads it only if its SHA-256 is the pinned one, because loading it runs code from the
file, and never lets the library download. Its label table is `config/classifier_table.yaml`;
the thresholds are placeholders until they are chosen on PILOT.

**Smoke test** on a folder of public, non-MIMIC images (the script refuses a folder laid out
like MIMIC-CXR):

```sh
UV_PROJECT_ENVIRONMENT=.venv-models uv run python scripts/smoke_test_models.py \
    --images <folder> --config <models.yaml> --out runs/smoke
```

It runs the seed graph (arm D, with a smoke-only call cap) and arm A (the single pass: findings
from the full image in one free-text call), then prints the parse failures per node, the calls
per study, the seconds per call, what arm D's region reads and zooms answered (per concept, the
studies read as present, indeterminate, absent or not at all, next to what the final evidence
kept) and the peak GPU memory. It
prints report text only with `--show-output`, each under its image's file name. By default it uses
`config/templates/smoke_placeholder.yaml`, **placeholder prompts for smoke tests only**: they
are refused everywhere else and give no results. `--templates
config/templates/templates_v0.1.yaml` runs the draft template set instead, whose wording is
tuned on PILOT and frozen before any experiment (decision 0017). `--template-sets V0,V1,V2,V3,V4`
runs arm D once per region-read variant on the same images and loaded models, then compares
them (decision 0020: V1 begins the reply with a description, V2 asks for seen findings only,
lists "absent" first and does not repeat a question's concept as a finding, V3 is both, V4 is
V3 with a finding tied to the description and "possible" tied to present_probable or
indeterminate, V5 is V3 with a per-concept checklist answered `not_seen` where a concept is not
seen, and guidance and controller reworded, and V6 is V5 with one item shape per concept and
an OTHER-only Part 1 where a region lists only OTHER, V7 is V6 with OTHER at most once
per region, and V8 is V7 with an OTHER-only Part 1 that does not name Part 2). A result on public images says which variants to try on PILOT, not which is
better. `--vlm <file>` swaps the configuration's `vlm` section for the file's (MedGemma-4B, say)
and keeps its roles, so another VLM runs the same sets; give each VLM its own `--out`.
`--quality-flags advisory` (the default, as in P0) logs and counts the quality check's region
flags without applying them; `--quality-flags hedge` applies them (the quality note, the hedge,
no negatives for a flagged region); the manifest records which. `scripts/compare_smoke_labels.py --runs <out> [--set V4]` prints the NIH labels next to a
VLM's runs of one set, with the report's stated and "Possible ..." sentences counted apart. Its
runs use the `SMOKE` split, allowed only in a manifest
marked `smoke_test: true`: the measures (`python -m chestxpg.tracing summarize`) and the report
export (`export_reports.py`) refuse them unless given `--allow-smoke`, and the reviewer app
lists them without measures. Real-model tests: `uv run pytest --gpu
tests/integration/test_real_models.py` with `CHESTXPG_MODELS_CONFIG` set.

**P0** on the studies of a split manifest (decision 0018). It uses the same key as
`prepare_data.py`, and the data directories come from the arguments or `CHESTXPG_MANIFEST_DIR`
and `CHESTXPG_JPG_DIR`:

```sh
UV_PROJECT_ENVIRONMENT=.venv-models uv run python scripts/run_pilot.py \
    --manifest-dir <dir> --jpg-dir <dir> --config <models.yaml> --out <dir outside the repo> \
    --max-calls 29 --limit 50
# the determinism check: rerun 20 of them and compare
UV_PROJECT_ENVIRONMENT=.venv-models uv run python scripts/run_pilot.py ... \
    --determinism <out>/pilot-D-<stamp> --limit 20
```

It runs arm A and the seed graph (arm D) with the draft template set and an integer call cap of
at least 28 (the seed's worst case; P0 used 29), on PILOT (default) or POOL. The quality check's region flags are advisory, logged
and counted but not applied, unless `--quality-flags hedge` (decision 0010). It refuses CONFIRM and TEST, because the graph and
the templates are not frozen. It prints counts only, and the run manifest records the GPUs,
the driver and CUDA versions, the package versions and each model's device map.

## Count a template round

```sh
uv run python scripts/pilot_counts.py --run <run> --manifest <dir>/manifest_pilot.csv \
    --jpg-dir <dir> [--copy-at 3] [--json]
```

The judging counts of a template round on PILOT, without evaluators (decisions 0019 and 0020,
amendments 2026-11-23): per concept, the studies whose final evidence holds it present or only
indeterminate next to those whose CheXpert label names it (positive or uncertain); list copying
per region read; not-assessed regions; `not_seen` items; guidance counts. It checks every
manifest hash against the key and prints counts and fixed names only. `run_pilot.py --offset N`
skips the first N studies, so `--offset 50 --limit 50` runs PILOT 51-100.

## Diagnose a run

```sh
uv run python scripts/diagnose_run.py runs/<run> [--json]
```

Per node and template: calls and their outcomes, parse failures by reason (`empty_reply`,
`refusal`, `not_json`, `missing_key`, `invalid_enum`, `wrong_type`, ...) and schema field,
answer distributions per concept, chosen and suggested actions, guidance calls, the OTHER
rate, `concept_unmapped`, `final_check_failed` by check, `budget_floor` and timing (decision
0019). It prints only counts and values from closed sets (node IDs, listed template IDs,
concepts, enum values, check names): never reply text, IDs, hashes or paths.

## Reviewer API

A read-only JSON API for the reviewer web app (decision 0013), under `/api/v1`: the graph
registry, each graph with its validation (every check I1–I4, B1–B9, worst-case calls and the
reserve), graph diffs, and run folders with their summary, studies and step-by-step
playback (calls and decisions joined to each step, the state replayed after it).

```sh
uv run python -m chestxpg.webapi --runs runs --graphs graphs   # http://127.0.0.1:8000/api/v1/meta
uv run python -m chestxpg.webapi export-openapi openapi.json   # schema for the frontend types
```

Options: `--vocab`, `--templates`, `--port`, `--cors-origin` (repeatable; default the Vite
dev server `http://localhost:5173`), `--code-version`. It binds to `127.0.0.1` by default;
another `--host` prints the hosting rules: there is no authentication, and only runs with
`backend_kind: scripted` (or IU X-Ray runs once the licence is confirmed) may ever be served
beyond the local machine; MIMIC-CXR-derived data never. The API has no write endpoints and
takes no file paths: graphs are named by registered ID, runs by folder name under the runs
directory, studies by hash.

## Reviewer web app

A read-only browser front end over the reviewer API (decision 0013), in `webapp/` (React,
TypeScript, Vite; Node 24, see `webapp/.nvmrc`). Stage 1: the graph list and explorer with
the validation panel, graph diffs, the run list, each run's summary dashboard and study
list, and study playback with the step panel and the report view.

**Production run** (one command after a build: the app and the API from one localhost
server):

```sh
cd webapp && npm ci && npm run build && cd ..
uv run python -m chestxpg.webapi --runs runs --graphs graphs --serve-frontend webapp/dist
```

Open <http://127.0.0.1:8000>. App routes are answered with the app, `/api/v1` with the API;
nothing outside `webapp/dist` is served.

**Development** (live reload):

```sh
uv run python -m chestxpg.webapi --runs runs --graphs graphs   # 1. the API on 127.0.0.1:8000
cd webapp && npm ci && npm run dev                              # 2. the app on 127.0.0.1:5173
```

Open <http://localhost:5173>; the dev server forwards `/api` to the local API.

**Tests.** `npm test` runs the unit and interaction tests (Vitest, jsdom; no browser). The
end-to-end smoke test runs Chromium against a SIMULATED demo run and the built app:

```sh
cd webapp && npm run build
npm run e2e                                    # Playwright's Chromium (npx playwright install chromium)
PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome npm run e2e   # or an installed Chromium or Chrome
```

It starts `scripts/serve_e2e.py` (a demo run in a temporary directory, served with
`webapp/dist` on 127.0.0.1:8799) and checks the disclaimer, the DRAFT seed and its
validation, the SIMULATED run and its dashboard, and two demo studies' playback and report.
CI runs it after the frontend build and keeps the Playwright report when it fails.

**Labelling and hosting** (decision 0013, data governance; spec §13):
- Every page shows "Research use only — not a diagnostic device"; scripted runs carry
  **SIMULATED** and draft graphs **DRAFT**, and neither can be hidden.
- The server binds to 127.0.0.1 by default and has no authentication; any other `--host`
  prints these rules.
- A public deployment may serve only runs with `backend_kind: scripted`, or IU X-Ray runs
  once the IU licence is confirmed.
- MIMIC-CXR images, reports or derived logs are never served from a publicly reachable
  deployment; logs with report text follow their dataset's rules.

The API types are generated from the committed schema `webapp/src/api/openapi.json`. After
an API change, re-export it (`uv run python -m chestxpg.webapi export-openapi
webapp/src/api/openapi.json`) and run `npm run gen:api` in `webapp/`; an integrity test and
CI fail while either is stale. Other scripts: `typecheck`, `lint`, `test`, `build`, `e2e`.

## Data rules

- **No datasets in the repository**: no images, reports, labels or derived text, in code,
  tests or fixtures. Code and tests make no downloads or network calls.
- **Run directories are never committed.** `runs/` is gitignored; run logs can hold
  dataset-derived text (decision 0011), and demo runs are kept out too.
- Logs carry hashed study IDs only.
- **The M0 manifests are never committed**: they hold dataset IDs (decision 0014).
- **Exports and scores are never committed**: the exports hold report text, and the scores are
  keyed by study hash and derived from it (decision 0015).
- `docs/spec/` is read-only; CI checks it against `docs/spec/SHA256SUMS`. A new spec version
  is added only by a researcher-approved exception, with `SHA256SUMS` updated in the same
  commit.

## Decision records

| # | Decision |
|---|---|
| [0001](docs/decisions/0001-enum-placement.md) | Spec enums live in code; vocabulary content stays in the vocabulary file |
| [0002](docs/decisions/0002-module-boundaries.md) | Module boundaries, one-way dependency direction and mutability rules |
| [0003](docs/decisions/0003-graph-schema-drafts.md) | Graph schema 1.1 drafts and the open items in the Phase 0 interfaces |
| [0004](docs/decisions/0004-vocabulary-loading-and-schemas.md) | Vocabulary loading, validation, hashing and region schema generation |
| [0005](docs/decisions/0005-state-rules-and-module-dependencies.md) | Evidence-record rules (R1–R7) and an amendment to module dependencies |
| [0006](docs/decisions/0006-condition-language.md) | Condition language: grammar, draft predicate set and parser |
| [0007](docs/decisions/0007-executor-core.md) | Executor core: control loop, DECIDE two-step, budget reserve, failure handling; scripted backends |
| [0008](docs/decisions/0008-graph-io-and-registry.md) | Canonical graph files, graph hash and the graph registry |
| [0009](docs/decisions/0009-graph-validator.md) | Graph validator: invariants I1–I4, checks B1–B9, B5 costs, template naming |
| [0010](docs/decisions/0010-node-runners.md) | Node runners and the end-to-end study |
| [0011](docs/decisions/0011-run-logging-and-measures.md) | Run logging, process measures and the SIMULATED flag for scripted runs |
| [0012](docs/decisions/0012-seed-graph.md) | Seed graph `seed-v0-draft`: design decisions D1–D13, template manifest, classifier table |
| [0013](docs/decisions/0013-reviewer-web-app.md) | Reviewer web app design (Stage 1) and per-step trace records |
| [0014](docs/decisions/0014-m0-data-pipeline.md) | M0 data pipeline for MIMIC-CXR: inclusion flow, strata, splits, format assumptions |
| [0015](docs/decisions/0015-evaluators-m1.md) | M1 evaluators, model adapters and pins, report and reference exports, per-arm scoring |
| [0016](docs/decisions/0016-model-backends-and-arm-a.md) | Real VLM and text-model backends, the separate models environment, arm A and its records, the smoke test |
| [0017](docs/decisions/0017-prompt-template-library.md) | Prompt template library v0.1 (draft): the template-set format, the placeholder mapping, the disagreements settled |
| [0018](docs/decisions/0018-p0-runner-and-run-environment.md) | The P0 runner (`run_pilot.py`, its determinism check) and the run environment in the manifest |
| [0019](docs/decisions/0019-classifier-second-read-and-run-diagnostics.md) | The TorchXRayVision second-read classifier and its label table, SECOND_READ target concepts, run diagnostics (`diagnose_run.py`) |
| [0020](docs/decisions/0020-region-read-prompt-variants.md) | Region-read prompt variants V1-V4 (`extends` and `options` in a template set), the smoke script's `--template-sets` comparison and read outcomes |
