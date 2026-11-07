# 0015 — M1 evaluators: gate scoring, RadGraph F1, GREEN counts, CheXbert strata

- **Date:** 2026-11-07
- **Status:** draft
- **Spec:** v0.7 §7.5 (D5–D8), §7.2, §8.3 (D11), §10.1–10.3, §11.6 item 10, §12.1, §12.4,
  §14 M1, §15; vocabulary v0.2 `evaluator_mappings`. MIMIC-CXR as the primary dataset
  (decision 0014).

## Context
M1 needs the three evaluators of §10 (GREEN as the test outcome, CheXbert labels for the
gate, RadGraph F1 as the secondary measure), the CheXbert strata of §8.3, and pinned
checkpoints (§12.1, §12.4). None existed. The spec leaves the CheXbert checkpoint source
[UNKNOWN] and asks for access and licences to be confirmed at M1.

The constraints of this task: no real data, no model weights and no network in code or tests;
models load from a local path given at run time; no new dependency without approval.
**Everything below has run only on synthetic report pairs and stub models.**

Published sources used besides the spec, read on 2026-11-07 on their default branches (not
pinned to a commit):
- GREEN's code, https://github.com/Stanford-AIMI/GREEN: `green_score/green.py`
  (`parse_error_counts`, sub-category names, greedy decoding) and `green_score/utils.py`
  (`make_prompt`, the output format). The README shows no raw example output.
- P04's reference implementation of RadGraph F1, https://github.com/rajpurkarlab/CXR-Report-Metric:
  `CXRMetric/radgraph_evaluate_model.py` (`compute_f1`, the entity and relation sets).

## Decision
**Module.** `src/chestxpg/evaluation/`, run by `scripts/score_reports.py`. It imports `vocab` and
`data` (`Stratum`, `file_sha256`); nothing imports it (decision 0002 amendment). No new
dependency.

**Tables come from the vocabulary** (hard rule 1). `LabelTables.from_vocabulary` reads
`evaluator_mappings.chexbert` through the new `Vocabulary.evaluator_mapping` (decision 0004
amendment): `all_labels`, `gate_labels`, `assertion_rule`, `family_collapse_sensitivity`,
`inverse_map` and `strata`. It refuses (`EvaluationError`): a missing block; a rule whose
`asserted` and `not_asserted` do not hold each of the four values exactly once; no `primary`
rule; a family that is empty, has a member outside the gate labels, shares a member with
another family or is named like a label; strata labels the labeler does not have.
`GreenCategories.from_vocabulary` reads `evaluator_mappings.green` (`categories_used`,
`categories_excluded`): together they must list (a)–(f) once each. An integrity test checks
that no label or family name appears in the module's code.

**One Evaluator protocol** (`protocol.py`): `info` (name, version, checkpoint pin, simulated)
and `score(pairs) -> list[StudyScore]`. A `ReportPair` holds a study hash (64 lowercase hex
digits, the tracer's form) and the two texts. Scores come back one per pair, in input order.
Each `StudyScore` carries the evaluator's name, version, checkpoint SHA-256 and `simulated`
flag, with `measures`: integers are counts, floats are scores, None is a measure the
evaluator could not produce. Each model sees each distinct text (or text pair) once per
batch, so batching never changes a score (tested). `version` (0.1.0 for each) is the
version of the scoring code here.

**Gate scoring** (`gate.py`, spec §7.5). `score_gate(generated_labels, reference_labels,
tables, rule=, collapse_families=)` gives one `LabelOutcome` per gate label (both sides'
assertion, the error kind, and the inverse map's concepts for the §7.2 attribution) and the
counts: a false finding is generated asserted and reference not; a missed finding is the
reverse; errors are their sum. Labels outside the gate set (No Finding, Pneumonia) never count.
`paired_vector(candidate, incumbent, measure=)` pairs two graphs' scores by study hash for the
errors or one guard category, giving d_i = candidate_i − incumbent_i.

**CheXbert** (`chexbert.py`). `CheXbertModel.label(texts)` returns, per text, the labeler's
labels with one of the four values. `CheXbertLabeler` wraps a model with the tables and the
pin and checks every output. `CheXbertEvaluator` scores every rule in the vocabulary
(`primary`, `sensitivity`) and the gate rule with the families collapsed
(`primary_families`), as §11.6 item 10 asks. Per variant its measures are `.false_findings`,
`.missed_findings` and `.errors`, and per scored label `.false_findings.<label>` and
`.missed_findings.<label>` (0 or 1).

**RadGraph F1** (`radgraph.py`, P04 p. 9). Entities match on exact tokens and entity label;
relations match on both endpoint entities and the relation type; the score is the mean of the
entity and relation F1. `set_f1` and `radgraph_f1` work on given sets; the extraction model is a
stub whose output is read in RadGraph's JSON form (`parse_annotation`).

**GREEN** (`green.py`, spec §10.1). `parse_green_output` reads the "Clinically Significant
Errors" section by the authors' rules (assumption A9). `GreenEvaluator` gives each used
category's count under its vocabulary name (`false_finding`, `missed_finding`,
`location_laterality`, `severity`), `significant_errors` = their sum ((e) and (f) left out;
never the GREEN ratio), `unparsed` and `missing_categories`. The model is given
(reference, candidate) pairs, the order of GREEN's own interface.

**Strata** (`strata.py`, spec §8.3). `CheXbertStrata` has the M0 `StrataSource` shape:
abnormal if any of the vocabulary's `strata.abnormal_if_any_asserted_in_reference` labels has a
value in `strata.asserted_means` (positive or uncertain) on the reference; otherwise normal.
`chexbert_strata(labeler, references)` labels references (study ID → Findings text) in one
batch. A test runs the M0 `prepare` with it on the synthetic MIMIC fixture. Its `name`, which
the manifest metadata records, is `chexbert-references@<checkpoint SHA-256>`, with
`-simulated` appended when the labels come from a stub or without a pin.

**Checkpoint pinning** (`checkpoints.py`). A `CheckpointPin` is a source plus a revision and a
SHA-256 given at run time. `verify_checkpoint` hashes the local checkpoint and refuses a
mismatch, naming the source only, before any model would load it. A directory checkpoint is
hashed as the SHA-256 of its sorted lines `<relative POSIX path>\0<file SHA-256>\n`.

| Evaluator | Source recorded | File | Licence recorded |
|---|---|---|---|
| CheXbert | Hugging Face `StanfordAIMI/RRG_scorers` | `chexbert.pth` | MIT (as the researcher gives it) |
| RadGraph, `--radgraph-source physionet` | PhysioNet `radgraph/1.0.0` (the original release) | given at run time | PhysioNet Credentialed Health Data License 1.5.0 (S03 §4.4; spec §12.1) |
| RadGraph, `--radgraph-source rrg-scorers` | Hugging Face `StanfordAIMI/RRG_scorers` | `radgraph.tar.gz` | to confirm (open question 2) |
| GREEN | Hugging Face `StanfordAIMI/GREEN-RadLlama2-7b` | the model directory | Llama 2 Community License |

**Model adapters** (`adapters.py`). `load_chexbert_model`, `load_radgraph_model` and
`load_green_model` take the local path and raise `AdapterUnavailable`: the real models need
PyTorch, `transformers` and RadGraph's inference code, which are not declared (open question
1). Stub models (`stubs.py`) are deterministic table lookups with `simulated = True`.

**The script** (`scripts/score_reports.py`; `evaluation/run.py`).
- **Inputs:** two JSON Lines files, one study per line: `{"study_hash": ..., "text": ...}`.
  Readers are strict: other keys, a bad hash, a repeated hash, a non-string text and an empty
  file are errors naming the side and the line, never a value. A byte order mark is ignored.
  Both files must hold the same studies; a mismatch is reported in counts only.
- **Evaluators:** `--evaluators` picks a subset (default all three). Each needs its checkpoint
  path, revision and SHA-256, and RadGraph its source. All checkpoints are checked before any
  model loads.
- **Outputs**, in a directory given on the command line, never overwritten: `scores.jsonl` has
  one `StudyScore` per study and evaluator, in study-hash order. `summary.json` has the
  integer measures summed per evaluator, the number of studies each measure is None for, the
  evaluators with their pins, the vocabulary version and hash, the input file hashes and the
  scores file's hash. Float measures (RadGraph F1) are scores and are not summarised. The bytes
  depend only on the inputs.
- **Refusals:** an output directory inside the repository, on the resolved path (links,
  junctions and case as the file system treats them), before anything is read (exit 2). Missing
  evaluator arguments (exit 2). Existing outputs, a malformed input, a checkpoint that does not
  match its pin, or unusable vocabulary tables (exit 1). A model that cannot load (exit 2).
  Nothing is written unless scoring succeeds.
- **Printing:** counts only (studies scored; per CheXbert variant false findings, missed
  findings, errors; GREEN's counts). Never report text, study hashes, paths or checkpoint
  hashes. A run with stub models prints and records `SIMULATED`.

**DRAFT markers introduced.**

| Marker | Location | Assumption |
|---|---|---|
| `spec§10.2` | `evaluation/radgraph.py` `set_f1` | two empty sets score 0, as P04's reference implementation gives (A7) |

**Assumptions.** Each is tested where it is code.

| # | Assumption | Basis |
|---|---|---|
| A1 | A labeler output holds exactly the vocabulary's 14 labels, each blank, positive, negative or uncertain; a missing or unknown label is an error, never a blank. That No Finding takes only blank or positive is not checked: it is outside the gate and the strata | S02 §3.1; spec §7.5 |
| A2 | The rule named `primary` decides the gate; every other rule in the file is a sensitivity analysis | Spec §7.5 |
| A3 | A collapsed family is one label, asserted if any member is asserted under the same rule. It gives at most one false or missed finding, takes the place of its first member, and maps to its members' concepts | Spec §7.5 D8 ("collapsed to one label"); the "any member" reading is ours |
| A4 | The family variant is scored under the primary rule only; family collapse under the sensitivity rule is not reported | §11.6 item 10 names the two as separate diagnostics |
| A5 | A paired vector needs the same studies on both sides, one rule and one family setting, and is ordered by study hash, so that a seeded bootstrap over it does not depend on input order | Spec §7.5; ordering ours |
| A6 | RadGraph entities and relations are sets, tokens are compared as written (case-sensitive), and every denominator of 0 gives 0 | P04's reference implementation (`compute_f1`) |
| A7 | Consequently two empty sets score 0. A short normal report with entities and no relations scores 0.5 against an identical one. DRAFT, open question 3 | Follows from A6 |
| A8 | The extractor's output for one report is RadGraph's JSON form: `entities` keyed by ID, each with `tokens`, `label` and `relations` as `[type, target ID]` pairs; other keys are ignored | The form P04's code reads; RadGraph 1.0.0 release |
| A9 | GREEN's significant-error section runs from `[Clinically Significant Errors]:` to the first blank line or the end. A section starting with "No" has no errors. Lines are `(a)`–`(f)`, or `(1)`–`(6)` when no lettered line exists. A count is the number after ": " and before ".". For a category given on two lines, the last readable one wins | The authors' parser, kept as written |
| A10 | Two departures from the authors' parser, both visible in the measures. Without the section the output is **unparsed** (all counts None, `unparsed` 1), not zero errors; this matches their `for_reward` mode. A used category without a readable count counts 0 as theirs does, and is counted in `missing_categories` | Ours: a silent 0 would bias the outcome towards fewer errors |
| A11 | The test examples of GREEN output are synthetic, written to the format of the authors' prompt template; the authors publish no raw example output | GREEN README and `make_prompt` |
| A12 | GREEN is given (reference, candidate), its own argument order; its prompt text stays in GREEN's package, none is in this repository | GREEN's interface; hard rule 3 |
| A13 | The strata labels are the vocabulary's `strata` list. An integrity test checks they equal the 12 labels the M0 pipeline derives from the concepts (`data.strata.pathology_labels`), and that `asserted_means` equals the primary rule | Spec §8.3; decision 0014 |
| A14 | A directory checkpoint is hashed by our own scheme (above), not by any hub's | Ours |
| A15 | The input format (JSON Lines keyed by study hash) is ours; a generated text may be empty | Ours; no export exists yet (open question 9) |
| A16 | Real adapters must be deterministic (GREEN's code decodes greedily, `do_sample=False`); only the stubs' determinism is tested here | §12.4; GREEN's `get_response` |

## Alternatives considered
- **Labels, rules or the family written in code**: against hard rule 1, and they would drift from
  the vocabulary.
- **A typed vocabulary accessor per table**, with the checks in the vocabulary loader: it would
  move the labeler's value set and the evaluators' semantics into `vocab`. A file missing a block
  the loader never needed would then also stop loading for every module (decision 0004
  amendment).
- **A second YAML reader in the evaluation module**: a duplicate parser of the same file.
- **The authors' GREEN parser unchanged**: an output without its section would count as zero
  errors (A10).
- **Model adapters importing PyTorch lazily** without declaring it: an undeclared dependency,
  and code no test can reach. The task says to ask first.
- **The gate's acceptance decision** (bootstrap bound, margin m, tolerances τ_c, ties rejected):
  not built. m and τ_c are open (§20 #11), and M1 asks only for the scores and paired vectors.

## Consequences
- **No real model runs yet.** The script stops at `AdapterUnavailable` after checking the
  checkpoints. M1's smoke test on 20 reports (§14) needs open question 1.
- **Before the first real run:** confirm the licences in the table above (§12.1), and check the
  CheXbert label order and class encoding in its source code when writing the adapter. Check
  GREEN's output on real pairs against A9–A10.
- **Strata:** when real CheXbert labels exist, pass `chexbert_strata(...)` to `prepare`. The
  strata change, so the splits and manifests must be regenerated (decision 0014).
  `prepare_data.py` is not wired to it yet. The `DRAFT(spec§8.3)` marker on `CheXpertFileStrata`
  stays until then.
- **The aggregator** (§7.2) can attribute errors through `LabelOutcome.concepts`; it is not
  built.

**Open questions.**
1. **Optional model dependencies.** The real adapters need PyTorch and `transformers` (CheXbert:
   a BERT model; GREEN: a 7B Llama 2 model, GPU), and RadGraph's inference code (the original
   DyGIE++ / AllenNLP stack, or the `radgraph` package that reads `radgraph.tar.gz`). Proposal:
   one optional extra, `evaluators`, with pinned versions, imported only inside the adapters, and
   tests that skip without it. **Needs approval.**
2. **RadGraph source.** PhysioNet 1.0.0 falls under the credentialed licence (§13 item 3). Whether
   the `radgraph.tar.gz` copy on RRG_scorers falls under it too is not established.
3. **Two empty sets in RadGraph F1:** 0 (P04's implementation, current), 1, or left out of the
   mean.
4. **Unparsed GREEN outputs:** how the primary analysis treats them (left out, rerun, or counted
   as missing). They are counted now, not imputed.
5. **Family collapse under the sensitivity rule:** reported or not (A4).
6. **CheXbert's 512-token limit** (S02 §6): the adapter's truncation, to be stated and logged.
7. **GREEN model name.** The task gives `StanfordAIMI/GREEN-RadLlama2-7b`; GREEN's README writes
   `StanfordAIMI/GREEN-radllama2-7b`. The revision pin is what matters.
8. **CheXbert checkpoint licence.** The spec has it [UNKNOWN] (§12.1). MIT is recorded as given;
   it is to be confirmed on the hub page.
9. **Inputs.** No tool writes the input files yet. Generated texts would come from run logs (the
   report export of B2.16). Reference Findings come from the data module, which writes no text by
   design (decision 0014). Both exports need a decision on where dataset-derived text may be
   written.
