# 0019 — Second-read classifier, SECOND_READ targets and run diagnostics

- **Date:** 2026-11-17
- **Status:** draft
- **Spec:** v0.7 §3.2, §3.4 B9, §5.2, §5.4, §7.3 E1, §9.1, §9.2, §10.2, §12.1, §12.3, §20 #39;
  v0.7.1 CC-5. Researcher decisions of 2026-11-17 (marked below).

## Context
Three needs.

- **The classifier.** The second-read classifier was a placeholder that gave no probabilities
  (decision 0016), and its label table had one row (decision 0012 D12).
- **SECOND_READ's reach.** The SECOND_READ runner attached classifier support to every entry
  whose concept is in the table, and the node had no target concept. With a full table, the
  seed's `second_read_heart` would have added support and disagreement flags to lung and
  pleural entries. That changes the seed beyond its design (decision 0012 D6: "re-examine the
  heart for cardiomegaly") and breaks V7-17 as v0.7.1 CC-5 restates it.
- **Diagnostics.** P0 needs per-node diagnostics of a run without printing anything from the
  data.

## Decision

### SECOND_READ targets (researcher decision, 2026-11-17)
- **The node:** `SecondReadNode.concepts` lists the concepts the read targets.
  - It is optional in the model (default empty), so older graph files still load. The schema
    stays `1.1`; the field is an item for spec v0.8.
- **The runner:** one classifier call gives every label, but support attaches only to entries
  of the node's targets. A node with no targets attaches nothing.
- **B9** (validator) checks each SECOND_READ:
  - at least one target, none listed twice;
  - each target active;
  - each target covered by the classifier table;
  - each target asked where the node hangs off: in the question set of a region covered by the
    TRIGGERS source, or, for an OPTION, by each ASSESS_REGION whose NEXT edge enters that
    DECIDE.
- **Without the table:** the table check cannot run, so a graph with a SECOND_READ has B9
  reported as **skipped** (not ok). A graph without one is unaffected.
- **Passing the table:** `validate`, `validate_file` and `validate_and_freeze` take
  `classifier_concepts`. The reviewer API (`--classifier-table`, default
  `config/classifier_table.yaml`), the demo run and the pilot runner pass the table's concepts.
- **The seed:** `second_read_heart` targets `[CARDIOMEGALY]`, which keeps V7-17 as stated.
  Its hash changes from `8784aac3…` to `8268cbb5…`.
- **Position rule for ZOOM and PROBE:** they get none yet (researcher decision). They are
  still checked only for an active concept. All five seed zooms already satisfy the rule.

### The classifier backend (researcher decision, 2026-11-17: weights `densenet121-res224-all`)
- **Library:** TorchXRayVision 1.5.7 (Apache-2.0; Cohen et al., MIDL 2022, arXiv:2111.00595),
  in the `models` extra. The lock adds scikit-image, imageio, tifffile and lazy-loader.
- **Weights:** `densenet121-res224-all` (Cohen et al., MIDL 2020, arXiv:2002.02497).
  - File `nih-pc-chex-mimic_ch-google-openi-kaggle-densenet121-d121-tw-lr001-rot45-tr15-sc15-seed0-best.pt`,
    from the library's v1 release on GitHub.
  - 28,382,008 bytes, SHA-256
    `56524913dd16a906422e8d8b66a7a5c46be1d82eb7ac012d8103776f1aa68899` (the file served on
    2026-11-17).
  - Trained on NIH, PadChest, CheXpert, MIMIC-CXR, Google, Open-i and RSNA data.
  - All 18 outputs have an operating threshold.
- **Loading (`models/classifier.py`):** the file is a pickled model, and the library loads it
  with `torch.load(weights_only=False)`, which runs code from the file.
  - `check_weights_file` refuses a missing file or another SHA-256 before the library is
    imported or touches the file.
  - The pinned `weights_file` must be the file name the library loads for those weights.
  - The library is pointed at the checked folder (`cache_dir`), so it finds the file and never
    downloads one. The library itself verifies no checksum.
- **Labels:** the library rescales each output so that its operating threshold maps to 0.5.
  An output without a threshold or without a label stays at a constant 0.5. Only outputs with
  both are labels (`supported_labels`).
- **Preprocessing:** the library's own: grey scale, its normalisation, a centre crop, and a
  resize to the weights' resolution (224).
- **Each call** records model `torchxrayvision/<weights>`, revision = the weights' SHA-256,
  zero tokens and its latency.
- **Configuration:** the optional `classifier` section of the model configuration pins
  library, weights, file, SHA-256, folder and device. The run manifest records all but the
  folder, plus the library version and the labels. Without the section, `NoClassifier` stays.
- **Checking the table:** `build_backends(classifier_table=...)` refuses a table label that
  the weights do not give. The pilot and smoke scripts pass the table.

### The label table (`config/classifier_table.yaml`)
One label per active concept the weights cover, matched by name to the concept's CheXpert
label in the vocabulary. The loader now refuses two labels for one concept, because the runner
keeps one verdict per concept.

| Our active concept | Classifier label |
|---|---|
| ATELECTASIS | Atelectasis |
| CARDIOMEGALY | Cardiomegaly |
| CONSOLIDATION | Consolidation |
| EDEMA | Edema |
| ENLARGED_CARDIOMEDIASTINUM | Enlarged Cardiomediastinum |
| FRACTURE | Fracture |
| LUNG_LESION | Lung Lesion |
| LUNG_OPACITY | Lung Opacity |
| PLEURAL_EFFUSION | Effusion (CheXpert's "Pleural Effusion") |
| PNEUMOTHORAX | Pneumothorax |
| **SUPPORT_DEVICE** | **not covered:** the weights have no such output |

Labels left out:
- **Nodule and Mass:** "Lung Lesion" already maps LUNG_LESION.
- **Infiltration:** "Lung Opacity" maps LUNG_OPACITY.
- **Emphysema and Fibrosis:** their concepts are candidates.
- **Pneumonia:** the concept is excluded.
- **Pleural_Thickening:** PLEURAL_OTHER is mapping-only.
- **Hernia:** no concept.

**DRAFT(spec§20#39):** every threshold stays at the placeholder 0.5, the library's own operating
point, set on its training data. It is a reasonable default for P0 and is chosen on PILOT
before M3 (researcher decision).

### Run diagnostics (`src/chestxpg/diagnostics/`, `scripts/diagnose_run.py`)
- **What it reports:**
  - per node and template: calls and outcomes, with latency and tokens;
  - parse failures by reason and schema field, for whole calls and for dropped items;
  - answer distributions (assertion, side, zone, yes/no answer) per node and concept;
  - per DECIDE: visits, guidance calls, `guidance_fail`, `advice_discarded`,
    `invalid_choice`, and chosen and suggested actions;
  - the OTHER rate, `concept_unmapped` by node, `final_check_failed` by check, `budget_floor`
    by node, and timing (study wall clock, calls per study, call latency).
- **Reasons:**
  - for whole calls: `empty_reply`, `refusal`, `not_json`;
  - for calls and dropped items: `missing_key`, `invalid_enum` (a string outside the field's
    values) and `wrong_type` (a non-string in an enum field, or a non-list);
  - for dropped items only: `unexpected_key`, `concept_unmapped`, `concept_not_asked`;
  - anything else is `other_schema`.
- **Replay:** reasons come from replaying each logged reply through the runners' own parsing
  (`executor.runners.replay_region_reply`, `replay_targeted_reply`).
  - The item parser now also names a reason and a schema field for each drop. Its log detail
    is unchanged.
  - An ASSESS_REGION call is replayed from its template ID, which names the node's covers and
    crop (B7). So neither the graph nor a new log field is needed, and existing logs work.
- **Closed sets:** every printed string comes from one: the run's node IDs (manifest), the
  listed template IDs, vocabulary concepts, enum values, final-check names, reason kinds and
  schema field names. Anything else prints as a placeholder: `(unknown node)`,
  `(unlisted template)`, `(not admissible)`, `(unknown check)`, `(invalid)`.
- **Never printed:** reply text, advice, reasons, report text, study hashes, run IDs or paths.
  Errors name neither the folder nor a logged value.
- **Checks:** a vocabulary whose SHA-256 differs from the run's is refused.
- **Output:** text tables by default, or `--json`.

**DRAFT markers introduced:** none beyond the thresholds' existing `DRAFT(spec§20#39)`.

## Alternatives considered
- **Keep the table at one row.** It would quietly cap what evolution can do. One classifier
  call can support several concepts, and evolution may add, for example, a lung second read.
- **Restrict support in the table or by region, not on the node.** This would be hidden from
  the graph and from E1.
- **Let the library download, or hash after loading.** The download is unverified, and loading
  runs the file.
- **Other weights.** `-chex` and `-nih` cover fewer of our concepts. `resnet50-res512-all` has
  no threshold for Lung Lesion or Enlarged Cardiomediastinum.
- **Strip free text from the diagnostics.** A closed set is the stronger guarantee: a value is
  printed only if it is known to be one of ours.
- **Record parse reasons at run time.** That needs a log-schema change, and older runs would
  have none. Replay uses the same code and works on every log.

## Consequences
- **Training-data overlap (stated limitation; C9).** The weights were trained partly on
  MIMIC-CXR (`mimic_ch`). The library does not say which split, so studies in our TEST split
  may have been seen. The researcher decided this is not an exclusion criterion; it is
  reported as a limitation. Open-i (IU X-Ray) is in the training data too.
- **The weights' terms are not stated** by the library; its Apache-2.0 licence covers the code.
  The training datasets' terms are to be checked for the licence record (§13, §14 M0).
- **Before a real run:** download the weights file once into the configured folder. The backend
  refuses it unless its SHA-256 matches.
- **Before M3:** choose thresholds on PILOT and replace the placeholders.
- **Spec v0.8:** add SECOND_READ's target concepts and the B9 rules for them.
- **Open:** a position rule for ZOOM and PROBE.
- **Diagnostics follow the parser:** a change to the runners' parsing changes the replayed
  reasons with it, by design.

### 2026-11-23 — `not_seen` counts and the round counts (task 3d)
- **The answers table** counts `not_seen` items per node and concept (field `assertion`, value
  `not_seen`); they are never dropped items.
- **`round_counts(run, vocabulary, copy_at=N)`** (`diagnostics/counts.py`) gives a template
  round's judging counts from a graph run's logs (researcher decisions 2026-11-23, O2 and O3):
  per study hash, the concepts the final evidence holds present or only indeterminate (OTHER
  left out); per region-read node, its parsed reads and those with at least N findings sharing
  one assertion (list copying); per region, the studies ending `not_assessed`; per concept, the
  `not_seen` items; and guidance calls, discarded advice, advice ending with a suggested-action
  line, and `invalid_choice` failures. It reads no data file, and its study hashes stay with
  the caller.
- **`scripts/pilot_counts.py`** joins them with the manifest and the MIMIC-CXR-JPG CheXpert label
  file (positive or uncertain is the reference, decision O2), through the data module: every
  manifest hash is checked against the key, and every run study must be in the manifest and the
  label file. It prints counts and fixed names (concept, node and region IDs, the run ID), as a
  table or `--json`; `--copy-at` defaults to 3 (decision O3) and must be at least 2. The labels
  come from the whole report, not only the Findings section, as M0's strata do.
- **Import directions are unchanged:** `diagnostics` still imports no `data`; the script joins.

**Tests:** `tests/integration/test_diagnose_run.py`, `tests/integration/test_pilot_counts.py`.

### Amendment 2026-11-23 (task 3d iteration 2): not_seen conflicts

- **`round_counts`** also counts, per concept, the region reads that answer the concept both
  not_seen and with an assertion (`not_seen_conflicts`). The parser keeps the assertion and
  drops the not_seen item; the count shows how often a read answers both ways, so a fix to the
  reply format (decision 0020, V6) can be checked. Yes/no answers are not counted.
- **`scripts/pilot_counts.py`** prints them after the not_seen items, and gives them in `--json`.

**Tests:** `tests/integration/test_pilot_counts.py`.

### Amendment 2026-11-24 (M3): thresholds chosen on PILOT

Spec v0.8 §20 #39 (thresholds) is decided by researcher decision; the table rows and their
concepts are unchanged.

- **`scripts/classifier_thresholds.py`** runs the configured classifier on every PILOT study's
  image and compares, per table label, the studies it flags (probability >= threshold) with the
  studies whose CheXpert label for the concept is positive or uncertain. Every manifest hash is
  checked against the key first. It prints counts and fixed names only and changes no file.
- **The rule.** A label with at least 10 reference positives keeps 0.5 when it flags 0.5x-2x as
  many studies as the reference; otherwise it takes the multiple of 0.05 whose flagged count is
  nearest the reference count (ties: nearer 0.5). A rarer label is not fitted: it takes the
  threshold most of the fitted labels share (ties: nearer 0.5; 0.5 if none). The shared step
  was added after the first PILOT run showed 0.5, the library's operating point, flagging 55-91
  of 150 studies for every label.
- **Result** (`config/classifier_table.yaml`): Edema 0.6; every other label 0.75. This
  replaces the `DRAFT(spec§20#39)` placeholder 0.5 above and in decisions 0010 and 0012.
- Thresholds are chosen on PILOT only, never on evaluator scores, and are frozen with the seed
  at M3.

**Tests:** `tests/integration/test_classifier_thresholds.py`.
