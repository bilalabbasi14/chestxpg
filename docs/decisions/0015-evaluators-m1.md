# 0015 — M1 evaluators: gate scoring, RadGraph F1, GREEN counts, CheXbert strata, exports

- **Date:** 2026-11-07
- **Status:** draft
- **Spec:** v0.7 §6 step 5, §7.5 (D5–D8), §7.2, §8.3 (D11), §10.1–10.3, §11.1, §11.6 item 10,
  §12.1, §12.4, §13 item 1, §14 M1, §15, B2.16; vocabulary v0.2 `evaluator_mappings`.
  MIMIC-CXR as the primary dataset (decision 0014).

## Context
M1 needs the three evaluators of §10: GREEN as the test outcome, CheXbert labels for the gate
and RadGraph F1 as the secondary measure. It also needs the CheXbert strata of §8.3 and pinned
checkpoints (§12.1, §12.4). None existed. The spec leaves the CheXbert checkpoint source
[UNKNOWN] and asks for access and licences to be confirmed at M1. Scoring also needs its inputs:
the generated reports from run logs (B2.16) and the reference Findings.

The constraints: no real data, no model weights and no network in code or tests; models load
from local paths given at run time. **Everything below has run only on synthetic text, with stub
models or tiny random models built in tests.** No real checkpoint has been loaded.

**Decided by the researcher, 2026-11-07** (after the first version of this record):
1. An optional extra, `evaluators`, with pinned versions. Its modules are imported only inside the
   adapters; tests skip without it; CI does not install it. Real-model tests are marked `gpu` and
   skipped by default. RadGraph through the `radgraph` package only if that package can load the
   original RadGraph 1.0.0 checkpoint from a local path; otherwise stop and report the options.
2. The RadGraph source is the PhysioNet release only (credentialed licence, local only); the
   RRG_scorers copy is not an option.
3. RadGraph F1 keeps P04's behaviour for empty sets (0), as a deliberate choice.
4. Unparsed GREEN outputs have missing counts, never zero. The summary reports the unparsed rate
   per arm and the complete-case studies; the primary analysis uses complete-case pairs.
5. `Vocabulary.evaluator_mapping` stays.
6. Two exports in JSON Lines keyed by study hash, refusing outputs inside the repository and
   printing counts only: the reports of a run (B2.16, labelled machine-generated) and the
   reference Findings of a manifest, a separate command, so that `prepare_data.py` still writes no
   text.

Published sources used besides the spec, read on 2026-11-07:
- GREEN: https://github.com/Stanford-AIMI/GREEN at `29567040fba813e1d62503954ec234e056807d05`:
  `green_score/green.py` (`GREEN`, `parse_error_counts`, decoding), `green_score/utils.py`
  (`make_prompt`, `clean_responses`), `setup.py` and `requirements.txt`. The README shows no raw
  example output.
- CheXbert: https://github.com/stanfordmlgroup/CheXbert at
  `6d22a96d73f18d0a7cf5b0dbebdac50cf8e4c1aa`: `src/constants.py`, `src/models/bert_labeler.py`,
  `src/bert_tokenizer.py`, `src/label.py`.
- P04's RadGraph F1: https://github.com/rajpurkarlab/CXR-Report-Metric,
  `CXRMetric/radgraph_evaluate_model.py` (`compute_f1`, the entity and relation sets), default
  branch.
- The `radgraph` package 0.1.18 (PyPI sdist; https://github.com/Stanford-AIMI/radgraph): its
  `RadGraph` loader, `utils.py` and vendored AllenNLP code. The PhysioNet page of RadGraph 1.0.0.

## Decision
**Module.** `src/chestxpg/evaluation/`. It imports `vocab`, `data` (`Stratum`, `file_sha256`, the
report files) and `tracing` (the run logs, for the report export). Nothing imports it (decision
0002 amendment). The scripts are `score_reports.py`, `export_reports.py` and
`export_references.py`.

**Tables come from the vocabulary** (hard rule 1). `LabelTables.from_vocabulary` reads
`evaluator_mappings.chexbert` through `Vocabulary.evaluator_mapping` (decision 0004 amendment):
`all_labels`, `gate_labels`, `assertion_rule`, `family_collapse_sensitivity`, `inverse_map` and
`strata`. It refuses (`EvaluationError`):
- a missing block;
- a rule whose `asserted` and `not_asserted` do not hold each of the four values exactly once;
- no `primary` rule;
- a family that is empty, has a member outside the gate labels, shares a member with another
  family or is named like a label;
- strata labels the labeler does not have.

`GreenCategories.from_vocabulary` reads `evaluator_mappings.green`: its used and excluded
categories must list (a)–(f) once each. CheXbert's head order is a model fact, not a vocabulary
table, so it lives in `config/chexbert.yaml` (below). An integrity test checks that no label or
family name appears in the module's code.

**One Evaluator protocol** (`protocol.py`): `info` and `score(pairs) -> list[StudyScore]`.
- A `ReportPair` holds a study hash (64 lowercase hex digits, the tracer's form) and the two
  texts. Scores come back one per pair, in input order.
- Each `StudyScore` carries the evaluator's name, version (0.1.0, the scoring code's) and
  checkpoint SHA-256, the `simulated` flag, and `measures`. Integers are counts, floats are
  scores, None is a measure the evaluator could not produce.
- `EvaluatorInfo` also records the model's `ModelDescription` (implementation with package
  versions, device), the other pinned files (`auxiliary`), and the SHA-256 of a configuration file
  the model reads.
- Each model sees each distinct text, or text pair, once per batch.

**Gate scoring** (`gate.py`, spec §7.5).
- `score_gate` gives one `LabelOutcome` per gate label: both sides' assertion, the error kind, and
  the inverse map's concepts for the §7.2 attribution.
- A false finding is generated asserted and reference not; a missed finding is the reverse; errors
  are their sum. Labels outside the gate set (No Finding, Pneumonia) never count.
- `paired_vector` pairs two graphs' scores by study hash, for the errors or one guard category.
- The acceptance decision is not built: it needs m and τ_c (§20 #11).

**CheXbert** (`chexbert.py`, `_chexbert_torch.py`).
- `CheXbertEvaluator` scores every rule in the vocabulary (`primary`, `sensitivity`) and the gate
  rule with the families collapsed (`primary_families`). Its measures are per variant and per
  scored label.
- The model follows CheXbert's own code: a BERT encoder, one linear head per label on the [CLS]
  state, and each head's argmax. Reports are stripped, newlines become spaces and runs of
  whitespace one space. They are tokenized, and over 512 IDs cut to the first 511 plus [SEP]; an
  empty report is [CLS][SEP]. Padding is 0 with an attention mask, in batches of 18.
- The architecture comes from the configuration of a local copy of `bert-base-uncased`, which
  also gives the tokenizer: the checkpoint holds the weights only. Every weight comes from
  `chexbert.pth`, under `model_state_dict`, with DataParallel's `module.` prefix removed, loaded
  strictly. The one exception: a stored `position_ids` buffer that current `transformers` no
  longer keeps is dropped.
- `config/chexbert.yaml` holds the head order, the class encoding (0 blank, 1 positive,
  2 negative, 3 uncertain; No Finding has 2 classes), the token limit and the batch size, from
  CheXbert's `constants.py`. Its SHA-256 is recorded with the evaluator. A check refuses a heads
  set other than the vocabulary's labels; an integrity test checks the order against CheXbert's.
- It runs on `cuda:0` if available, else the CPU. CheXbert's code is reimplemented, not imported:
  it has no package and its loader downloads `bert-base-uncased`.

**RadGraph F1** (`radgraph.py`, P04 p. 9). Entities match on exact tokens and entity label;
relations match on both endpoint entities and the relation type; the score is the mean of the
two F1s. As in P04's reference implementation:
- sets, so a repeated entity counts once;
- tokens compared as written;
- 0 wherever a denominator is 0.

So two empty sets score 0, and a short normal report with entities and no relations scores 0.5
against an identical one. **This is deliberate, for comparability with P04** (researcher
decision 3).

**RadGraph inference is not built**: see open question 1. `load_radgraph_model` raises
`AdapterUnavailable`, so the scoring script stops when RadGraph is selected.

**GREEN** (`green.py`, `_green_package.py`, spec §10.1).
- `parse_green_output` reads the "Clinically Significant Errors" section by the authors' rules
  (A9). An output without that section is **unparsed**: every count is None, never zero
  (researcher decision 4).
- `GreenEvaluator` gives each used category's count under its vocabulary name,
  `significant_errors` (their sum, (e) and (f) left out, never the GREEN ratio), `unparsed` and
  `missing_categories`.
- The model is GREEN's own package, `green_score.GREEN`, loaded from a local copy of the model
  directory. The package does the prompt (`make_prompt`, which keeps the first 300 words of each
  report), the chat template, greedy decoding (batches of 8, at most 2048 tokens, float16) and the
  output clean-up. No prompt text is in this repository (hard rule 3).
- Summary statistics are off, because they would download a sentence encoder. Its progress goes to
  stderr.
- More than one visible GPU is refused, because GREEN's class would then start distributed
  inference, which needs a launcher.

**Unparsed GREEN outputs and complete cases** (researcher decision 4). The scoring summary gives,
per arm, the number and rate of unparsed GREEN outputs. It also gives the number of
**complete-case studies**: those GREEN parsed in every arm scored together.
- **The primary analysis (§11.1) uses complete-case pairs.**
- **A PILOT unparsed rate above 5% must be fixed before pre-registration.**

**Strata** (`strata.py`, spec §8.3). `CheXbertStrata` has the M0 `StrataSource` shape.
- A study is abnormal if any of the vocabulary's `strata` labels is in its `asserted_means`
  (positive or uncertain) on the reference.
- `chexbert_strata(labeler, references)` labels study ID → Findings text in one batch, and is tested
  inside `prepare`.
- Its `name`, which the manifest metadata records, is `chexbert-references@<checkpoint SHA-256>`,
  with `-simulated` appended when the labels come from a stub.

**Checkpoint pinning** (`checkpoints.py`). A `CheckpointPin` is a source, a revision and a SHA-256
given at run time. Every pinned file of every selected evaluator is hashed and compared before
any model loads, and a mismatch is refused naming the source only. A directory is hashed as the
SHA-256 of its sorted lines `<relative POSIX path>\0<file SHA-256>\n`.

| Evaluator | Source recorded | Path | Licence recorded |
|---|---|---|---|
| CheXbert | Hugging Face `StanfordAIMI/RRG_scorers` | `chexbert.pth` | MIT (as the researcher gives it) |
| CheXbert's BERT | Hugging Face `google-bert/bert-base-uncased` | the tokenizer and configuration files | Apache-2.0 |
| RadGraph | PhysioNet `radgraph/1.0.0` | `models/model_checkpoint` | PhysioNet Credentialed Health Data License 1.5.0; local only |
| GREEN | Hugging Face `StanfordAIMI/GREEN-RadLlama2-7b` | the model directory | Llama 2 Community License |

**The extra `evaluators`** (pyproject.toml; `uv sync --extra evaluators`).

| Package | Pin | Why |
|---|---|---|
| `torch` | 2.5.1 | GREEN's package requires torch ≥ 2.4, < 2.6 |
| `transformers` | 4.40.0 | GREEN's package pins it exactly |
| `green-score` | git, commit `29567040fba8…` (version 0.0.13) | GREEN's own inference |
| `datasets` | 3.2.0 (uv constraint) | GREEN's `requirements.txt`; newer versions bring pyarrow > 18 |
| `pyarrow` | 18.1.0 (uv constraint) | GREEN pins numpy < 2, and pyarrow after 18 needs numpy 2 without declaring it |

The lock resolves the rest, including numpy 1.26.4, torchvision 0.20.1, tokenizers 0.19.1 and
sentence-transformers 3.1.1. The adapters set `HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE` and
`HF_DATASETS_OFFLINE` before importing anything, and load with `local_files_only`. mypy treats
the extra's modules as untyped whether or not they are installed.

**Tests.**
- Torch-free parts run in CI: the heads file, decoding, the input rules, and GREEN's adapter
  against a fake package.
- `test_chexbert_torch.py` builds a tiny random BERT and checkpoint and runs only with the extra.
  It passed locally with torch 2.5.1 and transformers 4.40.0 on the CPU.
- `test_real_evaluators.py` is marked `gpu`. It runs only with `--gpu`, the extra, and local paths
  in `CHESTXPG_CHEXBERT_CHECKPOINT`, `CHESTXPG_CHEXBERT_BERT_DIR` and `CHESTXPG_GREEN_MODEL`.

**Report files** (`data/report_files.py`): the format the exports write and the scoring script
reads.
- Line 1 is a header: format, version, kind (generated or reference) and label (the arm, e.g. `D`
  or `F1`, or `reference`). It also holds `machine_generated` with a fixed notice, which generated
  text must carry (§13 item 1), `simulated`, the number of studies, and the provenance.
- Every other line is `{"study_hash", "text"}`, in study-hash order. Files are never overwritten.
- Readers are strict, and errors name the side and the line, never a value.

**Report export** (`evaluation/exports.py`, `scripts/export_reports.py`; B2.16).
- Each study's final report text from a run directory. An empty report after a second
  `system_fail` (§5.2) is exported as empty and counted.
- The header names the run ID, arm (with the evolution run number for F: `F2`), split, graph and
  its hash, vocabulary hash and code version. `simulated` comes from the manifest's backend kind.
- A log with problems, a repeated study, a study without a final report, or an arm-F log mixing
  run numbers is refused. The run logs are read, never changed.

**Reference export** (`data/references.py`, `scripts/export_references.py`).
- The Findings of every study of one split manifest, read and extracted as the pipeline does. The
  key comes from the same place as for `prepare_data.py`.
- Every manifest row's hash is checked against the key before any report is read. A missing report,
  or one that no longer gives Findings, is an error naming the study hash.
- The header names the manifest and its SHA-256. `prepare_data.py` is unchanged and writes no text.

**The scoring script** (`scripts/score_reports.py`; `evaluation/run.py`).
- **Inputs:** `--generated` once per arm (the label comes from each header) and one `--reference`.
  A header of the wrong kind is refused, and so are two files of one arm. Every arm must hold the
  reference's studies; a mismatch is reported in counts only.
- **Evaluators:** `--evaluators` picks a subset. CheXbert needs its checkpoint and BERT directory
  with their pins, and reads `--chexbert-config` (default `config/chexbert.yaml`). RadGraph needs
  its checkpoint; GREEN needs its model directory. All pins are checked before any model loads.
- **Outputs**, in a directory given on the command line, never overwritten.
  - `scores.jsonl`: one record per study, arm and evaluator.
  - `summary.json`: per arm the integer measures summed and the None counts, plus GREEN's unparsed
    count and rate per arm and the complete-case count. It also holds the evaluators with their
    pins, models and configuration hash, the inputs with their headers and hashes, the vocabulary
    and the scores file's hash.
  - The bytes depend only on the inputs. The run is `simulated` if any model is a stub or any input
    comes from scripted backends.
- **Refusals:**
  - exit 2: an output directory inside the repository (checked on the resolved path, before
    anything is read); missing evaluator arguments; a model that cannot load (no extra; RadGraph);
  - exit 1: existing outputs, a malformed or mismatched input, a pin mismatch, or unusable
    vocabulary or heads tables.

  Nothing is written unless scoring succeeds.
- **Printing:** counts only, per arm: never report text, study hashes, paths or checkpoint hashes.

**End to end** (`tests/integration/test_scoring_e2e.py`): the synthetic MIMIC fixture's manifests,
a SIMULATED run of the seed graph on the TEST manifest's hashes, both exports, then the scoring
script with stub models.

**DRAFT markers.** None introduced. The marker on RadGraph F1's empty sets is removed (researcher
decision 3).

**Assumptions.** Each is tested where it is code.

| # | Assumption | Basis |
|---|---|---|
| A1 | A labeler output holds exactly the vocabulary's 14 labels, each blank, positive, negative or uncertain; a missing or unknown label is an error, never a blank | S02 §3.1; spec §7.5 |
| A2 | The rule named `primary` decides the gate; every other rule in the file is a sensitivity analysis | Spec §7.5 |
| A3 | A collapsed family is one label, asserted if any member is asserted under the same rule. It gives at most one false or missed finding, takes its first member's place, and maps to its members' concepts | Spec §7.5 D8; the "any member" reading is ours |
| A4 | The family variant is scored under the primary rule only | §11.6 item 10 names the two as separate diagnostics |
| A5 | A paired vector needs the same studies, one rule and one family setting, and is ordered by study hash | Spec §7.5; ordering ours |
| A6 | RadGraph sets, case-sensitive tokens, 0 for every zero denominator, so two empty sets score 0 | P04's reference implementation; researcher decision 3 |
| A7 | The RadGraph output for one report is RadGraph's JSON form: `entities` keyed by ID, each with `tokens`, `label` and `relations` as `[type, target ID]` pairs | The form P04's code and the `radgraph` package use |
| A8 | GREEN's section, its "No" rule, numbered lines, counts after ": " and before ".", and the last readable line per category, as in the authors' parser | GREEN's `parse_error_counts` |
| A9 | Departures from the authors' parser, both visible: no section → unparsed (counts None, never zero); a used category without a readable count counts 0 and is counted in `missing_categories` | Ours; researcher decision 4 |
| A10 | The test examples of GREEN output are synthetic, written to the authors' template format | GREEN README and `make_prompt` |
| A11 | The strata labels are the vocabulary's `strata` list; an integrity test checks they equal the M0 pipeline's 12 labels | Spec §8.3; decision 0014 |
| A12 | A directory is hashed by our own scheme, not by any hub's | Ours |
| A13 | CheXbert as reimplemented gives CheXbert's labels: the architecture and steps above, with `bert-base-uncased`'s configuration and tokenizer. Not verified on the real checkpoint | CheXbert's code; open question 3 |
| A14 | GREEN as its package runs it is GREEN: we change nothing in it but where its prints go. Its outputs can depend on how pairs are batched (float16, left padding), so they are reproducible for the same input files, in which pairs come in study-hash order | GREEN's code |
| A15 | GREEN loads the model directory with `trust_remote_code=True`, as its code does: code in that directory would run. The directory is pinned by its hash | GREEN's code |
| A16 | The report file format (header and lines) is ours; a generated text may be empty | Ours |
| A17 | A run's `simulated` flag comes from `backend_kind` in its manifest: `scripted` true, `model` false, anything else unknown (None) | Decision 0011 |

## Alternatives considered
- **Labels, rules, the family or CheXbert's head order in code**: against hard rule 1.
- **A typed vocabulary accessor per table**: it would move the evaluators' semantics into `vocab`
  (decision 0004 amendment).
- **The authors' GREEN parser unchanged**: an output without its section would count as zero
  errors (A9).
- **GREEN's prompt copied into this repository**: a second copy to drift, and prompt text the
  project keeps out of the code (hard rule 3).
- **`f1chexbert` for CheXbert**: it downloads `chexbert.pth` and `bert-base-uncased` from the hub.
- **The `radgraph` package with the RRG_scorers checkpoint**: excluded by researcher decision 2.
- **The newest torch and transformers**: GREEN's package pins transformers 4.40.0 and torch < 2.6.
- **The gate's acceptance decision**: needs m and τ_c (§20 #11).

## Consequences
- **No real model has run.** Before M1's smoke test on 20 reports (§14), run
  `pytest --gpu tests/integration/test_real_evaluators.py` with the local copies, on the machine
  that will score.
- **GPU wheels.** PyPI's torch 2.5.1 is CUDA 12.4 on Linux and CPU-only on Windows. A GPU on
  Windows needs PyTorch's own index, which the lock does not use.
- **Strata:** when real CheXbert labels exist, pass `chexbert_strata(...)` to `prepare` and
  regenerate the splits (decision 0014). `prepare_data.py` is not wired to it yet; the
  `DRAFT(spec§8.3)` marker on `CheXpertFileStrata` stays.
- **The aggregator** (§7.2) can attribute errors through `LabelOutcome.concepts`; it is not built.

**Open questions.**
1. **RadGraph inference: stopped (researcher decision 1).** What the `radgraph` package 0.1.18
   does:
   - `RadGraph(model_type="radgraph", model_cache_dir=<dir>)` loads from `<dir>/radgraph/`
     without downloading when that directory is not empty.
   - It needs exactly `config.json`, `vocabulary/` and `weights.th` there, loaded strictly into
     its own DyGIE++ reimplementation.
   - Its tokenizer and embedder are built from the transformer named in `config.json`
     (PubMedBERT, per the PhysioNet page) through `from_pretrained`. That is a hub download
     unless a local copy is given.
   - Its preprocessing for `radgraph` is the original inference regular expression.

   What PhysioNet's `models/model_checkpoint` holds is not on its public page. So whether it has
   that layout, and whether its state dict fits strictly, can only be checked with the
   credentialed files, which this machine does not have. **Options:**
   - (a) the researcher runs a verification on the local checkpoint and synthetic text: the
     package in a scratch environment, a local PubMedBERT copy, strict load, the JSON form; if it
     passes, the adapter uses the package;
   - (b) the original DyGIE++/AllenNLP stack of PhysioNet's `inference.py`, in a separate older
     environment, writing RadGraph JSON that an adapter reads;
   - (c) the §15 fallback: no RadGraph F1; the robustness rule uses CheXbert only.
2. **Family collapse under the sensitivity rule:** reported or not (A4).
3. **CheXbert's checkpoint:** confirm the MIT licence on the hub page (§12.1 has it [UNKNOWN]). On
   the first real load, confirm that the strict load passes and that the `gpu` tests' expected
   labels hold.
4. **GREEN's model name:** the README writes `StanfordAIMI/GREEN-radllama2-7b`; the revision pin
   is what matters.
5. **GREEN's dependency set:** its package brings opencv-python, sentence-transformers, datasets,
   scikit-learn, matplotlib and others, used or not, and pins old torch and transformers. A later
   RadGraph or VLM stack may need newer versions, and then GREEN would need its own environment.

## Amendments

### 2026-11-08 — Arm A's runs are exported too; two environments
The report export reads arm A's single-pass logs (decision 0016) as well as graph runs: each
study's Findings text, labelled `A`, with a header naming the run ID, split and code version.
The `evaluators` extra and the new `models` extra are declared as conflicting, so the lock
resolves each on its own, and they install into separate environments
(`UV_PROJECT_ENVIRONMENT=.venv-evaluators` / `.venv-models`). The evaluation module never
imports the model backends, nor the reverse; an integrity test checks both directions.

**Tests:** `tests/integration/test_export_single_pass.py`, `tests/unit/models/test_loaders.py`.

### 2026-11-10 — Smoke-test runs are exported only on request
The report export refuses a run on the SMOKE split (decision 0016 amendment), graph or arm A,
unless `allow_smoke=True` (`export_reports.py --allow-smoke`); the header's source then holds
`smoke_test: true`, and every other export's holds `smoke_test: false`.

**Tests:** `tests/integration/test_export_smoke.py`.

### 2026-11-20 — The reference export takes `--limit`
**Problem.** Scoring pairs every arm with the reference file and refuses any study held by one
side only (spec v0.8 §11.1: paired comparisons). P0 runs the first 50 studies of the PILOT
manifest (`run_pilot.py --limit 50`, decision 0018), but the reference export always wrote the
whole manifest, 150 studies, so P0's reports could not be scored.

**Decision.** `export_references(..., limit=N)` and `export_references.py --limit N` export the
first N studies in manifest order, read by the same `read_manifest`, which is the selection
`run_pilot.py --limit N` runs.
- **Hashes:** every row's hash is still checked against the key before any report is read,
  the rows beyond the limit too.
- **The header** still names the whole manifest and its SHA-256, and its source adds
  `first: N`. Without a limit the key is absent and the file's bytes are as before.
- **The limit** must be at least 1 (`ValueError`; the script refuses it with exit 2). A limit
  above the manifest's size exports every study, as the runner then runs every study.
- **Not chosen:** a cut copy of the manifest. The header would then name the copy, not the
  split's hashed manifest.

**Tests:** `tests/unit/data/test_references.py` (the first N in order, the header, unchanged
bytes without a limit, a limit above the size, hashes checked beyond the limit, a limit below
1), `tests/integration/test_export_references.py` (the option and its refusals).

### 2026-11-21 — GREEN's batch size can be set (researcher decision)
**Problem.** GREEN's package judges pairs in batches of 8 (`green_score.GREEN.batch_size`,
up to 2048 tokens each, float16). On the lab GPU, an NVIDIA RTX 4000 Ada with 20 GB, the
7B model and a batch of 8 do not fit: scoring stopped twice with CUDA out of memory, also with
PyTorch's `expandable_segments` allocator setting.

**Decision.**
- `load_green_model(model_dir, batch_size=N)` and `score_reports.py --green-batch-size N` set
  the package's batch size after loading it; the package reads it each time it judges pairs.
  The default is the authors' 8 (`GREEN_AUTHORS_BATCH_SIZE`); a size below 1 is refused before
  the package loads (`EvaluationError`; the script exits 2).
- **Recorded:** the batch size is part of the evaluator's model description
  (`...; batch size N`), so every `summary.json` names it.
- **Fixed across runs** (researcher decision): GREEN's outputs can depend on how pairs are
  batched (A14), so the batch size used for P0 stays the same for every later scoring run,
  TEST included. The chosen size is **4**, or **2** if 4 does not fit; the size that runs is
  recorded with the P0 scores.
- **Not chosen:** a quantised GREEN (changes the evaluator), or scoring on another machine
  (moves credentialed data).

**Tests:** `tests/unit/evaluation/test_green_package.py` (default 8, a smaller size set and
recorded, sizes below 1 refused), `tests/integration/test_score_reports.py` (the option, its
default and its refusals).

### 2026-11-23 — The reference export takes `--offset` (task 3d)
`export_references(..., offset=N, limit=M)` and `export_references.py --offset N --limit M`
export the M studies after the first N in manifest order, as `run_pilot.py --offset N --limit
M` runs them (decision 0018, amendment 2026-11-23), for the check run on PILOT 51-100. An offset
below 0 is refused (`ValueError`; the script exits 2), and one at or past the manifest's size is
refused (`DataFileError`). The header's source names `offset` when one is given, next to
`first`; without either the bytes are as before. Every row's hash is still checked.

**Tests:** `tests/unit/data/test_references.py`, `tests/integration/test_export_references.py`.

### Amendment 2026-11-24: RadGraph inference (open question 1, option a)

Researcher decision 2026-11-24: check option (a) on the lab machine; if it passes, build the
adapter. It passed.

- **The check.** PhysioNet radgraph/1.0.0 `models/model_checkpoint/model.tar.gz` holds
  `config.json`, `weights.th` and `vocabulary/`, the layout the `radgraph` package 0.1.18 loads.
  In a scratch environment (torch 2.5.1, transformers 4.40.0, as this extra) the strict state-dict
  load passed, offline, with a local copy of the transformer `config.json` names (PubMedBERT,
  `microsoft/BiomedNLP-PubMedBERT-base-uncased-abstract-fulltext`, now BiomedBERT on the hub).
  Outputs on synthetic sentences parse with `parse_annotation`.
- **One departure from the package.** Its `RadGraph.forward` tags each report
  `"dataset": "radgraph"`, so the model looks for the label namespaces `radgraph__...`; the
  original checkpoint's are `None__...` (trained without a dataset key), and inference fails.
  The adapter therefore builds the original `inference.py` input itself (`doc_key`,
  `sentences`, the same punctuation split, no dataset key) and runs the package's reader and
  model on it. The package's postprocessing gives RadGraph's JSON form.
- **`_radgraph_package.py`** extracts the archive to a temporary directory, points the
  extracted `config.json`'s two `model_name` fields at the local transformer, loads, and removes
  the directory. `load_radgraph_model(checkpoint, *, bert_dir)` replaces the stopping stub.
- **Pins.** `RADGRAPH_SOURCE.path` is now the archive file (the folder also holds a loose
  vocabulary copy that is not used). New `PUBMEDBERT_SOURCE` (MIT); `scripts/score_reports.py`
  takes `--radgraph-bert-dir`, `--radgraph-bert-revision`, `--radgraph-bert-sha256`, recorded
  as RadGraph's auxiliary pin.
- **Dependencies.** The `evaluators` extra adds `radgraph==0.1.18` and `requests` (imported by
  the package, not declared). The lock only adds packages; no existing version changes.
- **Determinism.** On the GPU, repeated calls and one-text calls give the same annotations as a
  batch (`tests/integration/test_real_evaluators.py`, `--gpu`).

**Tests:** `tests/unit/evaluation/test_radgraph_package.py`, `test_protocol.py`,
`test_checkpoints.py`, `tests/integration/test_score_reports.py`, `test_scoring_e2e.py`,
`test_real_evaluators.py`.

### Amendment 2026-12-01: GREEN batch size 2 for TEST (pre-registration A-0 v1.0, deviation 1)
**Problem.** The pre-registration's frozen setup (its Appendix A) names GREEN batch size 4, the
size used since P0. On TEST, scoring at 4 stopped with CUDA out of memory in arm B's pairs,
after arm D's were judged. Arm B's reports are several times longer than arm D's and were never
scored on PILOT, so size 4 had not met inputs of that length. The failure depends on the inputs,
so a retry at 4 fails again.

**Decision.** Every TEST scoring run uses batch size **2**: arms D, B and A, and arm D's reports
re-rendered with the second lexicon, all scored again at 2. This is the fallback the
2026-11-21 amendment set ("4, or 2 if 4 does not fit"). No arm is scored at 4: GREEN's outputs
can depend on batching (A14), and one size across arms keeps the D − B contrast under one
evaluator setting. The size is in each `summary.json` (the model description names it).

**Reported** as a deviation from the signed pre-registration, dated and explained with the
results (pre-registration A-0 v1.0 §14). No code changes: `--green-batch-size` already exists.
