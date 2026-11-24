# 0016 — Model backends, arm A and its records, the smoke test

- **Date:** 2026-11-08
- **Status:** draft
- **Spec:** v0.7 §2, §3.2 (crop geometry), §4.2, §5.2, §9.1, §9.2, §12.1, §12.3, §12.4, §14 M2

## Context
M2 needs arm A and P0, so the backends behind the existing protocols must be able to run real
models: the VLM (Qwen2.5-VL-7B-Instruct, with MedGemma-4B as the alternative, §12.1) and the text
models of the guidance, controller, writer, verifier and final-check roles. §9.1 leaves two
things open for arm A: a free-text VLM request (the current request type requires an output
schema), and how a graph-less arm is logged. Template text is still unwritten (§3.2, §9.4).

Constraints: no MIMIC data, no network in tests, no weights in the repository; models load from
a local path or a pinned Hugging Face revision given at run time; model dependencies only in an
optional extra.

**Decided by the researcher, 2026-11-08:**
- The `models` extra: torch 2.9.1, transformers 4.57.6 (the last 4.x line), accelerate 1.12.0 and
  Pillow 12.1.1. torchvision 0.24.1 was added after the check below showed that Qwen2.5-VL cannot
  load without it.
- No bitsandbytes (quantisation `none` only) and no vLLM for now.
- `models` is a separate environment from `evaluators`. The two install commands are documented,
  the extras are mutually exclusive in the lock, and the model-backend code never imports the
  evaluation adapters.

## Decision
**Two environments.** `[tool.uv] conflicts` declares `evaluators` and `models` incompatible:
- the lock resolves each extra on its own fork (torch 2.5.1 with transformers 4.40.0 for GREEN;
  torch 2.9.1 with transformers 4.57.6 here);
- `uv sync` refuses both together;
- the base install and CI are unchanged.

Each environment lives in its own directory (`.venv-*/` is git-ignored):

```
UV_PROJECT_ENVIRONMENT=.venv-models     uv sync --extra models       # VLM and text models
UV_PROJECT_ENVIRONMENT=.venv-evaluators uv sync --extra evaluators   # CheXbert, GREEN
```

**Module `src/chestxpg/models/`.**
- It imports `backends`, `executor` (`Backends`) and `tracing` (`BackendKind`), and never
  `evaluation`; `evaluation` never imports it. Integrity tests check both directions.
- torch, transformers, accelerate and Pillow are imported only inside the loader and the image
  loader, never at package import (tested in a subprocess, with and without the extra).
- mypy treats them as untyped in every environment.

| File | Holds |
|---|---|
| `config.py` | `ModelConfig`, `BackendsConfig`, `TextRole` |
| `templates.py`, `fields.py` | template sets; the fields a request gives a template |
| `parsing.py` | the raw reply → parsed object rule |
| `images.py` | image store by file hash; hemithorax crop geometry |
| `engine.py`, `calls.py` | the engine protocol; one call's rendering and metadata |
| `vlm.py`, `text.py` | `ModelVLM` (`VLM` and `FreeTextVLM`); `ModelGuidance`, `ModelController`, `ModelTextLLM`, `RoleTextLLM` |
| `build.py`, `loaders.py`, `_hf.py` | `build_backends`, `ModelBackends`, `NoClassifier`; `load_engine`; the transformers engine |

**Configuration** (`config/models.example.yaml`):
- **A model's fields:** `family` (`qwen2.5-vl`, `medgemma`, or `causal-lm` for a text-only model),
  `model_id` and `revision` (40 lowercase hex digits: a commit, never a branch), and optional
  `path` (a local copy made from that revision; without it the revision is downloaded at run
  time, never in tests). Also `dtype` (bfloat16, float16, float32), `quantisation` (`none`;
  anything else is refused until approved), `max_new_tokens` and `device` (`auto`, `cpu`,
  `cuda[:n]`).
- **No decoding fields:** decoding comes with each request.
- **The VLM** must be a vision family.
- **Text roles:** each names a model, either `vlm` (the VLM's language model in text mode, §12.1)
  or a key of `text_models`, and all five must be given.
- **Engines:** `build_backends` loads one engine per distinct model, so a model serving several
  roles loads once.
- **The manifest** records the VLM and each role separately (model, revision, dtype,
  quantisation, cap, device and the implementation with package versions), never a path.

**Templates.** Prompt text lives only in template-set files (hard rule 3):
- **Structure:** `id`, `status` (`placeholder`, `draft`, `frozen`), and `templates`, mapping an
  ID or an `prefix*suffix` pattern to text with `{field}` placeholders. An exact ID wins, then
  the longest matching pattern.
- **Fields:** a backend renders the request's template with fields built from that request only
  (`fields.py`, §4.2). A field the request does not give is an error, raised before any
  generation. Structured values are JSON; call IDs, image references and decoding are never
  fields.
- **Hash:** the rendered template's SHA-256 travels in the new `CallMeta.template_hash` and is
  logged (§12.3). It stays None for backends that render nothing.
- **The placeholder set** `config/templates/smoke_placeholder.yaml` (`status: placeholder`, every
  text marked) covers every manifest ID and arm A's. `load_template_set` refuses it unless the
  caller passes `allow_placeholder=True`, which only the smoke script does. **It must never
  produce a result.**

**Every call's metadata** (§12.3):
- the model ID and pinned revision, and the quantisation as `<quantisation>/<dtype>`;
- the decoding applied: the request's temperature and seed, and the token cap actually used (the
  model's `max_new_tokens`, or the request's when that is lower, as the advice cap);
- tokens in (the prompt with image tokens) and out (the new tokens);
- latency, and GPU-seconds (on a GPU, the call timed between CUDA synchronisations; None on the
  CPU);
- the template hash;
- the raw reply, untruncated, and the parsed object.

**Decoding** (§9.2): temperature 0 is greedy (`do_sample=False`, the model's own sampling
defaults cleared). A temperature above 0, which only PROBE uses, samples after seeding torch with
the request's seed.

**Parsing.** The reply is stripped; a fenced block gives its inside; then the first JSON object
from the first `{`. Anything else is None. Content is never repaired: the runners check items
(§2, §5.2). The controller reads `{"action", "reason"}`; anything else is the empty action,
which the executor treats as proceed. The new `ControllerResponse.raw_output` carries the reply,
and the executor logs it instead of the action alone. Backends without it (scripted) log as
before.

**Images and crops.**
- An image is known by the SHA-256 of its bytes, which is the `image_ref`, so no path reaches a
  log.
- Crops are named by patient side, the patient's right on the viewer's left, and cut at the
  original resolution (§3.2, §8.3).
- **`DRAFT(spec§3.2)`:** the crops are the image's halves at the vertical midline, full height.
  The spec fixes the side mapping and "fixed fractions", not the fractions. An integrity test
  asserts the mapping.

**The engine** (`_hf.py`):
- **Vision models:** `AutoModelForImageTextToText` with the processor. The image processor is the
  PIL one (`use_fast=False`, one code path for every image), and the tokenizer is the fast one.
- **Text models:** `AutoModelForCausalLM` with the tokenizer.
- **Loading:** from the local copy with `local_files_only` (and the HF offline switches set), or
  from the hub at the pinned revision.
- **Calls:** one user turn holds the images, then the prompt, through the model's own chat
  template. The pad token is the tokenizer's. Only new tokens are decoded, without special
  tokens.
- **Peak GPU memory:** `max_memory_allocated` summed over visible GPUs.

**The second-read classifier is not built** (§12.1, §20 #39). `NoClassifier` gives no
probabilities, so SECOND_READ adds no support, and the manifest says so.

**Arm A** (§9.1):
- **Request:** `VLMFreeTextRequest` (call ID, template ID, image reference, decoding: no schema,
  no crop, no question set) behind a new `FreeTextVLM` protocol (`describe`), so that the graph
  arms' `VLM` keeps structured requests only. The response is `VLMFreeTextResponse` (raw output,
  meta).
- **Runner:** `chestxpg.arms.run_single_pass` makes one call per study at temperature 0 with
  template `single_pass:findings_v1`.
- **Failures (§5.2 where it applies):** a call that raises is logged as `error` and the study is
  rerun once. A recovered study records `system_fail`; after two failures the Findings are
  empty. An empty reply is a refusal, with no retry, since there is nothing to parse.
- **Findings:** the reply with surrounding whitespace removed.

**Arm A's records.** Graph-less, in their own files of a run directory, so a graph run's reader
never takes them for its own:
- `arm_manifest.json`: run ID, arm (A only), split, config (backend kind, models, templates),
  code version, start and end;
- `arm_calls.jsonl`: the §12.3 fields that apply (no graph, vocabulary, node or step;
  `parsed_output` always null);
- `arm_studies.jsonl`: Findings, outcome, failures, attempts, and totals (the graph runs'
  `StudyTotals`).

`load_single_pass_run` reads them. The report export (decision 0015) reads them as arm `A`.

**The smoke script** (`scripts/smoke_test_models.py`).
- **Runs:** the seed graph (arm D, on an in-memory copy with a SMOKE-ONLY call cap of 33, its
  worst case) and arm A, on a folder of public images, using the configuration and the
  placeholder templates by default.
- **Prints:** per arm, the parse failures per node, the calls per study and the seconds per call,
  then the peak GPU memory. Counts and timings only, and report text only with `--show-output`,
  where characters the console cannot encode are escaped.
- **Refuses:** an output directory in the repository other than its git-ignored `runs/`, and a
  folder whose files are laid out like MIMIC-CXR or whose names mention it.
- **Studies:** each image's file hash stands for its study ID.
- **Marking:** the runs use the SMOKE split, with `smoke_test: true` in their manifests (A15;
  amendment 2026-11-10).

**Checked on a tiny random model** (scratch, not a repository test): a two-layer Qwen2.5-VL
built from the real config with shrunk sizes, and the real processor files at the pinned
revision, on the CPU in the models environment.
- **Results:** free text deterministic at temperature 0; structured reads on the image and both
  crops (about half the image tokens each); seeded sampling reproducible; a text role through the
  VLM's processor.
- **The smoke script end to end:** 17 calls for the seed graph's study and 1 for arm A, timings
  and per-node counts.
- **Fixed after the check:** torchvision was needed (above); `use_fast=False` on the whole
  processor also made the tokenizer slow; the `torch_dtype` argument is deprecated (now `dtype`);
  pad-token notices on every call; and the console encoding with `--show-output`.
- **Not checked:** MedGemma, a gated repository.

**DRAFT markers introduced.**

| Marker | Location | Assumption |
|---|---|---|
| `spec§3.2` | `models/images.py` `MIDLINE_FRACTION` | hemithorax crops are the image's halves at the vertical midline, full height |

**Assumptions.**

| # | Assumption | Basis |
|---|---|---|
| A1 | A revision is a 40-hex commit; a local copy records the commit it was made from, unchecked | §12.4 "model revision hashes" |
| A2 | The call log's `quantisation` is `<quantisation>/<dtype>`, since dtype changes outputs as much | §12.3; ours |
| A3 | The token cap applied is the model's `max_new_tokens` unless the request asks less | §4.3 advice cap |
| A4 | Greedy decoding at temperature 0 is deterministic on one machine and software stack; bit-identity across GPUs or versions is not claimed | §9.2, §12.4 |
| A5 | The parsed object is the first JSON object in the reply (inside a fence if there is one); nothing is repaired | §2 item-by-item parsing |
| A6 | An unreadable controller reply is the empty action, i.e. proceed | §5.2 |
| A7 | Template fields are the request's content only, serialised as JSON; images go to the model separately | §4.2, §5.1 |
| A8 | The VLM in text mode serves a text role through its own processor and chat template with no image | §12.1 |
| A9 | Images are decoded as RGB; the crop geometry is a DRAFT (above) | §3.2, §8.3 |
| A10 | Arm A: full image, one call, temperature 0, no output schema, no retry on refusal, one rerun after a system failure | §9.1, §5.2 |
| A11 | Arm A's Findings are the reply stripped of surrounding whitespace, otherwise as written | §9.1 free text |
| A12 | Arm A's logs: their own files and record types, no graph or vocabulary hash (arm A uses neither, §4.5) | §9.1 open point |
| A13 | A smoke-test image's file SHA-256 stands for its study ID | public images have no study ID |
| A14 | The seed graph's smoke cap is its worst case, 33, on an in-memory copy | decision 0012 |
| A15 | Smoke runs use the SMOKE split, with `smoke_test: true` (amendment 2026-11-10) | researcher decision |
| A16 | The image processor is the PIL one for every image; the tokenizer the fast one | researcher choice |

## Alternatives considered
- **One environment for both extras**: impossible; GREEN pins transformers 4.40.0.
- **transformers 5.x**: newest, but several APIs changed and nothing could be run to check them
  (researcher choice).
- **An output-schema-free mode of `VLMRequest`**: every graph runner relies on the schema; a separate
  request type and protocol keep the two apart.
- **Arm A in the graph-run records with sentinel graph fields**: they would read as a graph run, and
  the reviewer app and measures would misread them.
- **Prompt text in code for the smoke test**: against hard rule 3; the placeholder file is refused by
  default instead.
- **Building Qwen2.5-VL's processor without its video part**: transformers refuses it.

## Consequences
- **Before P0** (§14 M2): write the real template set on PILOT (`draft`), confirm the crop
  fractions after the orientation check, and run
  `pytest --gpu tests/integration/test_real_models.py` and the smoke script on the GPU machine
  with the pinned models.
- **GPU wheels:** PyPI's torch 2.9.1 is CPU-only on Windows. A Windows GPU needs PyTorch's own
  index, which the lock does not use.
- **Measures and the reviewer app** read graph runs only; arm A's logs are read by the export.

**Open questions.**
1. **MedGemma** is not checked: its repository is gated (Health AI Developer Foundations terms),
   so its processor could not be fetched here. Confirm the licence and run the `gpu` tests with
   it.
2. **transformers 4.57.6 warns** about an "incorrect regex pattern" (a Mistral tokenizer issue)
   when loading Qwen's tokenizer. It looks like a false positive of that release; check that
   tokenization of the real model matches the hub's.
3. **The second-read classifier** (TorchXRayVision candidate, §12.1) and its table (§20 #39).
4. ~~A split for smoke and dry runs~~: the SMOKE split (amendment 2026-11-10).
5. **Quantisation and vLLM**, if P0 shows memory or speed needs them.
6. **Arm B** (the no-graph agent, M4) and the refiner role (M7) are not built.

## Amendments

### 2026-11-10 — The SMOKE split (researcher decision)
`Split.SMOKE` is not a data split: it labels smoke tests of the real models. A manifest uses it
if and only if its `config` holds `smoke_test: true` (`tracing.check_smoke_split`, applied to
`RunManifest` and `SinglePassManifest`). The converse is checked as well, so that a smoke test
can never pass for a PILOT or other data-split run. The smoke script uses it for both arms and
for every study.

- **Measures** (`measure_log`, `measure_run`, `summarize`) refuse a SMOKE run with
  `TracingError("smoke_run")` unless `allow_smoke=True`; `python -m chestxpg.tracing summarize`
  takes `--allow-smoke`. A summary measured on request has `smoke_test: true` and a SMOKE TEST
  banner in its Markdown.
- **The reviewer API** does not ask. Its run list shows a SMOKE run with its manifest and an
  `error` saying it is not measured; `GET /runs/{run}` answers 409. Its studies and steps can
  still be read.
- **The report export** refuses a SMOKE run, graph or arm A, unless `allow_smoke=True`
  (`export_reports.py --allow-smoke`). The header's source then says `smoke_test: true`.
- **Scoring** reads report files only and is unchanged; a smoke run reaches it only through an
  export made on request.

The enum value is `SMOKE`, upper case like the other splits. The OpenAPI export, the generated
frontend types and the web app fixtures are regenerated.

**Tests:** `tests/integration/test_smoke_split.py`, `tests/integration/test_export_smoke.py`,
`tests/integration/test_smoke_models.py`.

### 2026-11-10 — The template library (decision 0017)
- **A7 amended:**
  - **Study content:** it still comes from the request alone.
  - **Fixed vocabulary text:** display names, scope, sides and zones are looked up by the
    IDs the request carries.
  - **Line formats and optional blocks:** they are fragments of the template set.
  - **Effect on the backends:** `build_backends`, `ModelVLM` and `ModelTextLLM` take the
    vocabulary, and the smoke script passes it.
- **Templates:** a template has a system and a user part, and the engine sends the system
  part as the system message.
  - **Fragments:** inserted with `{@name}`.
  - **Patterns:** may hold several wildcards.
  - **Stricter retry:** derived from its base.
  - **`second_read_v1`:** a tool, not a prompt.
  - **Hash:** taken over both parts and the set's fragments (decision 0017, amendment
    2026-11-10).
- **Arm A's template ID:** `arm_a_findings_v1`, not `single_pass:findings_v1`. It is listed in
  `graphs/arm_templates.txt`.
- **The placeholder set** (`smoke-placeholder-v1`) uses the new format and fields. It is still
  refused outside smoke runs. `--templates config/templates/templates_v0.1.yaml` runs the
  draft set.

**Tests:** `tests/unit/models/`, `tests/integration/test_template_library.py`,
`tests/integration/test_smoke_models.py`.

### 2026-11-13 — The image processor pinned and recorded (decision 0017)
- **A16 made explicit:** each vision family pins its PIL image processor class
  (`IMAGE_PROCESSORS`): `Qwen2VLImageProcessor` for Qwen2.5-VL, `Gemma3ImageProcessor` for
  MedGemma. The engine refuses any other class, with `BackendUnavailable`.
- **The manifest** also records the VLM's image processor, `models.vlm.image_processor`:
  its class and settings.
- **The smoke script** prints the class.
- **Why:** see decision 0017, amendment 2026-11-13, item 2.

**Tests:** `tests/unit/models/test_config.py`, `test_engine.py`, `test_build.py`,
`tests/integration/test_smoke_models.py`, `tests/integration/test_real_models.py` (marked
`gpu`).

### 2026-11-13 — No report-writer role (spec v0.7.3 W-1)
- **The roles:** `TextRole` and `TextLLMRole` lose `report_writer`. The roles are guidance,
  controller, verifier and final check.
  - A configuration that still names `report_writer` is refused, and the message says why.
  - `config/models.example.yaml` no longer lists it.
- **The request:** `TextLLMRequest.planned_sentences` is removed.
- **A14:** the smoke cap is the seed's worst case, 30 (was 33), and the reserve 16.
- **Scripted helpers:** `plan_writer`, `perfect_writer` and `sentences_reply` are removed.

**Tests:** `tests/unit/models/test_config.py`, `test_build.py`, `test_backends.py`,
`test_fields.py`.

### 2026-11-17 — The second-read classifier is built (decision 0019)
- **Configuration:** `BackendsConfig.classifier`, optional: library, weights, weights file,
  SHA-256, folder and device. Without it, `NoClassifier` stays and the manifest says so.
- **Build:** `build_backends(load_classifier=..., classifier_table=...)` loads the TorchXRayVision
  weights after their hash check and refuses a table label the weights do not give.
- **Manifest:** the classifier's pinned weights, library version and labels; never its folder.

**Tests:** `tests/unit/models/test_classifier.py`, `test_build.py`,
`tests/integration/test_real_models.py` (marked `gpu`).

### 2026-11-19 — No final-check role (researcher decision)
- **The roles:** `TextRole` and `TextLLMRole` lose `final_check`. The text-model roles are
  guidance, controller and verifier, and the text LLM serves the verifier only.
  - A configuration that still names `final_check` is refused, and the message says why, as
    for `report_writer`.
  - `config/models.example.yaml` no longer lists it.
- **The request:** `TextLLMRequest.report` is removed; only the final check used it.

**Tests:** `tests/unit/models/test_config.py`, `test_build.py`, `test_fields.py`.

### 2026-11-20 — MedGemma-4B is the PILOT's VLM (researcher decision)
Spec v0.7 §12.1 leaves the VLM open: one open VLM of 4-8B parameters [DECISION]. The researcher
chose **MedGemma-4B**:
- **The model:** `google/medgemma-4b-it` at revision `290cda5eeccbee130f987c4ad74a59ae6f196408`,
  gated under the Health AI Developer Foundations terms.
- **The example configuration** (`config/models.example.yaml`) names it as the `vlm`.
  Qwen2.5-VL-7B-Instruct, at its pinned revision, stays as a commented alternative.
- **Every text role still names `vlm`,** so MedGemma also serves guidance, the controller
  and the verifier, in text mode.
- **Precision:**
  - bfloat16 where the GPU has it;
  - float32 on a GPU without it (a T4), since Gemma 3 models overflow in float16.

  In float32 over two T4s the smoke runs peaked at about 17 GiB.
- **Public-image smoke runs** informed the choice; they are diagnostics, not results. There,
  with the quality flags advisory (decision 0010, amendment 2026-11-20), MedGemma's region
  reads over-called less than Qwen2.5-VL's. It still called the enlarged cardiomediastinum on
  every image.
- **No code names a model.** The run manifests record the VLM and each role as before.

**Tests:** `tests/unit/models/test_config.py`: the example configuration is valid, its VLM is
MedGemma-4B at that revision, and every text role uses it.

### 2026-11-23 — The verifier role is unused (researcher decision)
VERIFY_EVIDENCE makes no model call (decision 0010, amendment 2026-11-23). The `verifier` text
role and `TextLLMRole.VERIFIER` are kept, unused, so the text-model interface stays in place for
the refiner (M7); `config/models.example.yaml` says so next to the role. A configuration still
names it, and it still maps to the VLM in text mode, so nothing extra loads. The real-model test
of a text role's request is removed with the verifier's template.

**Tests:** `tests/integration/test_real_models.py` (marked `gpu`; 8 passed on the lab GPU).

### Amendment 2026-11-25: arm B

Arm B is built (decision 0021). `arms` now also holds `agent.py`; the models backends render arm
B's subclassed requests (the draft, the check results, the zoom's finding) and its controller's
reply with the finding. Arm A is unchanged.
