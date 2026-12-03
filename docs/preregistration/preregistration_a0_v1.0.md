# Pre-registration: ChestXPG, fallback design A-0 (RQ2 on MIMIC-CXR TEST)

| | |
|---|---|
| Version | 1.0 (for signature) |
| Prepared | 2026-11-30 |
| Design | Spec v0.8, with the researcher decisions recorded up to the date below (§13 of this document lists those that close spec v0.8 §20 items) |
| Code | Commit of the merge that adds this document to `main` (recorded in §14 after signing) |
| Status | Binding from the date both researchers sign; no TEST run before that date (Spec v0.8 §6.1 R-1a; §14 M8) |

**Signatures** (both required before the first TEST run)

| Researcher | Signature | Date |
|---|---|---|
| Ali | Muhammad Ali |2026-11-30|
| Bilal | Ahmad Bilal Abbasi |2026-11-30|

---

## 1. Scope: fallback A-0

The study was designed to answer two questions on the same frozen setup: RQ1 (does PG-style self-evolution of the procedural graph reduce errors?) and RQ2 (does executing a frozen procedural graph reduce errors compared with a matched agent without a graph?). The supervisor confirmed RQ1 as primary and RQ2 as secondary (Spec v0.8 §20 #2).

**RQ1 is reported as not testable** in this study (Spec v0.8 §15, §17.1 "not testable, distinct from falsified"; §20 #53, decided 2026-11-28). The evidence, fixed before this document:

1. **Refiner dry run (§14 M7).** The criterion, fixed in advance, was a schema-valid operation set in at least 50% of dry-run rounds. Over 72 rounds (six configurations of 12 rounds each), **no round produced an operation set that both changed the graph and passed every check**. The configurations were: two pre-set wording rounds; the V72-5 restriction; and a second refiner model (Qwen2.5-7B-Instruct) with and without the restriction (decision 0024, amendment 2026-11-28). The local refiners either could not keep the output format (MedGemma-4B) or restated the graph's current values (Qwen2.5-7B).
2. **Limitations of that finding (stated, not tested).**
   - A larger refiner might succeed; the published procedure used much larger models. The lab GPU (20 GB) and the local-only data rule (Spec v0.8 §13.3) exclude those here.
   - The refiner prompt is long (about 10,000 tokens).
   - The dry run used a fixed incumbent graph, so later rounds converged on the same set.
3. **Headroom (P1, §14 M5)** passed: procedural share 0.393, Wilson 95% CI 0.319–0.473, above the 0.30 threshold. The probe control confirmed 29 of 40 true positives (0.725). Without LUNG_OPACITY the share is 0.314 (0.236–0.402). This is reported in the headroom analysis (§9).
4. **Gate noise (P2)** was run but is vacuous: the null edits sat on an edge whose target cannot change a report. It is reported as such and plays no part in the decision.

Consequences:
- Arms F₁–F₃, the evolution loop, CONFIRM, the gate and the refiner are **not run**. Everything RQ1-specific in Spec v0.8 §12.4's pre-registration list (K, m, τ_c, DEV/VAL sizes, the executable library, the refiner prompt, the gate rules, the per-run and transfer rules) is **not applicable**.
- RQ2 becomes the study's only confirmatory question. This is the "minimum defensible study" of Spec v0.8 §15: A, B and D on MIMIC-CXR TEST, plus the headroom analysis.

## 2. Research question and hypothesis

**RQ2.** With a fixed vision-language model and identical tools, does executing the frozen, clinically informed procedural graph (arm D) reduce clinically significant errors per study in generated chest X-ray Findings, compared with a multi-step agent without the graph (arm B)? Both arms use the same guidance-then-decision call structure and a comparable inference-call budget. In arm D, the graph is executed with guaranteed regional coverage and verification, plus PG-style advice generated from the local subgraph.

**H2.** Arm D produces fewer clinically significant errors per study than arm B: the paired mean difference D − B is below 0, and its 95% CI excludes 0.

The test is two-sided at α = 0.05. With RQ1 not run, there is one confirmatory contrast and no multiplicity correction.

## 3. Arms

All arms use the same VLM, revision, dtype, image processor, decoding (temperature 0, greedy), classifier, label table, thresholds and crop geometry (Spec v0.8 §9.2; the full frozen setup is in Appendix A).

| Arm | What it is | Frozen as | Call cap |
|---|---|---|---|
| **A** single pass | The VLM writes Findings from the full image in one call (free text) | Template `arm_a_findings_v1` in the set below | 1 |
| **B** no-graph agent | Same VLM, guidance and controller roles, and tools (zoom, classifier second read). Draft, then a loop of guidance → decision → tool, then revision. Generic advice from tool descriptions. Free text; no coverage invariants, evidence record, verifier or vocabulary | Template set `arm-b-v1`, SHA-256 `e7d95816…cae2c`, frozen at M4 (decision 0021) | 11 |
| **D** frozen seed graph | Graph `seed-v1` executed per Spec v0.8 §3–6: seven region reads, DECIDE nodes with graph-derived guidance, optional zooms and a classifier second read, verifier V1–V3, final check F1, code-rendered report from the frozen vocabulary and first lexicon | Graph `seed-v1`, SHA-256 `9a3cd076…6f82` (registry status frozen); templates `templates-v0.1-region-v8`, SHA-256 `eb66b747…6cb5c`, frozen at M3 (decision 0020 amendment 2026-11-25) | 29 |

**Budget matching.** The protocol matches B's cap to D's mean realised calls on PILOT (Spec v0.8 §9.3).
- On PILOT 1–50, B realised 10.7 calls per study against D's 8.92: 20% more. That falls outside the ±10% target (decision M4-B-freeze, recorded as a departure).
- B's steps cost three calls each, so no cap gives D's mean exactly.
- The difference favours **B**, the comparator, so it works against H2.
- It is handled by the matched-calls sensitivity analysis (§7.4).

## 4. Data

- **Dataset.**
  - Images and metadata: MIMIC-CXR-JPG 2.1.0.
  - Reports: MIMIC-CXR 2.1.0.
  - Access: each researcher's own PhysioNet credentials and data use agreement.
  - All processing on the lab machine with local models only (Spec v0.8 §8.1, §13).
- **TEST.**
  - Source: the official MIMIC-CXR test split, after the inclusion and exclusion steps of Spec v0.8 §8.2. These are: frontal image (PA, else AP, else the lowest `dicom_id`); a separate Findings section of at least 3 words; no combined Findings-and-Impression header; a strata label present; one study per patient (seeded choice).
  - Selection: M0 pipeline (decision 0014), same seed and key as every earlier split.
  - **n = 279 studies from 279 patients**, every eligible study. Strata (D11, CheXpert label file): 213 abnormal, 66 normal.
  - TEST manifest SHA-256 `421ed25e…ffcab15`. No TEST subject appears in any other split ("official test overlap subjects" = 0 in the M0 metadata).
- **Reference.** The first Findings section of each TEST report, normalised as in Spec v0.8 §8.3. References are exported once, from the manifest, before scoring.
- **Not used.** CONFIRM (no role under A-0; it stays untouched), POOL and PILOT (already used for development).

## 5. Run procedure

1. **Order.** D, then B, then A, each on all 279 TEST studies in manifest order, **once** (Spec v0.8 §6.1 R-1c applied to every arm). No scoring until all three runs are complete; then TEST is scored **once**.
2. **Frozen setup** (R-1b). Appendix A applies from the first TEST run to the last. A change to any item there means D is rerun on TEST under the new setup, and the change and its reason are reported.
3. **Interruptions.** A run stopped by a crash, power loss or out-of-memory error resumes from its last checkpoint with the same setup. Studies already completed are not repeated. This is not a rerun, and it is reported. If resumption is impossible, the arm's run restarts from the beginning; this is reported, and the incomplete run is never scored.
4. **Failures inside a study** follow Spec v0.8 §5.2 (retries, forced template, `system_fail`). **Every report an arm produces is scored as produced**, including forced-template and empty reports: an empty report is that arm's output for that study, not missing data.
5. **Determinism.** The P0 determinism check passed (20 of 20 identical fingerprints). It is not repeated on TEST.
6. **Logging.** Every run writes the Spec v0.8 §12.3 logs and manifest. Each TEST run gets a line in the run register (run ID, commit, setup, manifest hash).

## 6. Outcomes

### 6.1 Primary outcome

**GREEN clinically significant errors per study**: the sum of categories (a) false finding, (b) missed finding, (c) location or laterality and (d) severity. The count is used, never the GREEN ratio.
- Evaluator: GREEN-RadLlama2-7b, revision `832389d5…`, checkpoint SHA-256 `6de72576…`.
- Scoring: generated Findings against reference Findings (Spec v0.8 §10.1, §10.3; decision 0015).

**Categories (e) and (f) are excluded** (Spec v0.8 §20 #50). These are "mentions a comparison not in the reference" and "omits a comparison". MIMIC-CXR references often compare with prior studies ("unchanged", "new since"), but **no arm sees a prior study**. Scoring (e)/(f) would count every arm as erring on information it cannot have. That would add noise unrelated to the procedure, and it would penalise the arms unequally only through how often their wording happens to sound comparative. The (e)/(f) counts are reported descriptively per arm.

**Unparsed GREEN outputs** are missing, never zero. The primary analysis is **complete-case**: studies with a parsed GREEN output for both D and B. The unparsed rate on PILOT was 0 of 100 outputs, below the 5% limit.

### 6.2 Secondary outcomes (robustness, exploratory)

| Measure | Definition | Direction of "better" |
|---|---|---|
| CheXbert asserted disagreements | Per study, the number of the 12 pathology labels on which the generated and reference labels disagree under the primary rule (positive or uncertain = asserted). Checkpoint `chexbert.pth`, revision `6646433b…`, SHA-256 `6550703c…`; local `bert-base-uncased`, revision `86b5e093…` | Lower |
| RadGraph F1 | Mean of entity F1 and relation F1 (exact token plus entity label), as in RadGraph-based report scoring. RadGraph 1.0.0 (PhysioNet) with its pinned PubMedBERT; 0 for empty sets (decision 0015) | Higher |
| GREEN categories (a)–(d) separately | Per study | Lower |

Other secondary measures, all **exploratory**, per arm with 95% CIs (Spec v0.8 §10.2) are:
- realised calls, tokens, wall-clock per study;
- report length (words);
- `study_normal` distribution.

For D only:
- region coverage;
- evidence traceability;
- `not_assessed` rate;
- `OTHER` and unmapped-concept rates;
- `unsupported_negative` count (expected 0);
- `final_check_failed`, `budget_floor`, `system_fail` and forced-template counts;
- guidance-call rate, advice adherence and the discarded-advice rate (for D and B).

**Not reported** (not built): the internal-contradiction detector and the laterality indicator of Spec v0.8 §10.2. Laterality is represented only by GREEN category (c).

## 7. Analysis

### 7.1 Primary analysis

- **Statistic:** the mean over complete-case studies of d_i = errors_i(D) − errors_i(B), with a 95% percentile bootstrap CI (10,000 resamples of studies with replacement; seed 20261130).
- **H2 is supported** if the CI lies entirely below 0. **H2 counts against** if the CI includes 0 or lies above 0 (Spec v0.8 §17.2 #1).
- **Robustness check:** a two-sided Wilcoxon signed-rank test on the same d_i (zero differences dropped). It is reported alongside the primary result, and does not replace it.

### 7.2 Cross-evaluator robustness rule (Spec v0.8 §11.1)

A significant primary result is **robust** only if both of the following point the same way as GREEN:
- the mean paired difference in CheXbert asserted disagreements (lower = better);
- the mean paired difference in RadGraph F1 (higher = better).

Otherwise it is **evaluator-dependent**. Same-way means same sign of the point estimate; no additional tests are run. If RadGraph inference fails on TEST for a technical reason, the rule uses CheXbert alone, and this is stated.

### 7.3 Trade-off test (Spec v0.8 §11.3)

For each GREEN category (a)–(d): the paired bootstrap of the mean D − B difference (same resamples and seed). The two-sided p-value is 2 × min(share of resampled means ≤ 0, share ≥ 0), capped at 1, then Holm-adjusted across the four categories.

H2 counts against (Spec v0.8 §17.2 #2) if fewer missed findings in D come with a Holm-significant **increase** in false findings. Any Holm-significant increase in another category alongside a primary improvement is reported as a trade-off.

### 7.4 Matched-calls sensitivity (Spec v0.8 §9.3 item 2)

- **When it runs:** if B's and D's mean realised calls on TEST differ by more than 10% (expected, §3).
- **Analysis:** the primary statistic recomputed on the studies where B's and D's realised calls differ by at most 1.
- **H2 counts against** (Spec v0.8 §17.2 #3) if a significant primary difference disappears there: the matched-subset CI includes 0 **and** the point estimate is less than half the full-sample estimate.
- **Fewer than 50 matched studies:** the subset is reported as not estimable, and the result is stated as "the effect at a stated cost difference" (Spec v0.8 §15).

### 7.5 Arm A

Arm A is a **descriptive anchor**. D − A and B − A are reported with bootstrap CIs (same procedure), with no hypothesis test and no claim attached.

### 7.6 Lexicon-swap sensitivity (Spec v0.8 §11.6 item 10; V7-11)

- D's TEST reports are re-rendered from D's logged evidence records with the second lexicon (`config/lexicon_second.yaml`, frozen at M2b), through the same renderer. Only the wording changes, and no model call is made.
- Both renderings are scored with GREEN, CheXbert and RadGraph F1.
- Reported:
  - the lexicon effect within D, with CI;
  - D − B under each lexicon.
- The D − B contrast is **phrasing-dependent** if its sign differs between lexicons, or if its CI excludes 0 under one lexicon only. This limits the claim without counting against H2 (Spec v0.8 §17.2). No α is spent.

### 7.7 Missing data and exclusions

- No study is excluded after TEST is drawn, apart from the GREEN complete-case rule in §6.1.
- GREEN unparsed counts are reported per arm.
- Secondary measures use every study for which the measure exists.
- If more than 5% of complete-case pairs are lost to unparsed GREEN outputs, a sensitivity analysis is also reported, scoring unparsed outputs as the arm's mean (not as zero).

### 7.8 Implementation

The analysis is implemented as a script in this repository, tested on synthetic data and on PILOT scores, before TEST is scored. Its commit is recorded in the run register before scoring. If the script and this document disagree, this document governs and the difference is reported.

## 8. Sample size and power

n is fixed at **279** by availability: every eligible study in the official test split. It is not chosen from budget or results.
- Spec v0.8 §11.5 sizes n from σ_d and a pre-set δ (planning 350–500). Since n cannot exceed 279, this document fixes the **smallest difference detectable** instead: a recorded departure (§13).
- σ_d proxy: the paired SD of GREEN significant errors between the frozen arm D and arm A on PILOT 51–100 is **2.01** (n = 50, mean difference +1.12). There was no D − B paired estimate: B was never scored on PILOT, so that tuning against references could not happen.
- Detectable difference at α = 0.05 (two-sided), n = 279, δ = (z₀.₉₇₅ + z_power) · σ_d / √n:

| σ_d | 80% power | 90% power |
|---|---|---|
| 2.0 (PILOT proxy) | **0.34** | 0.39 |
| 2.5 | 0.42 | 0.49 |
| 3.0 | 0.50 | 0.58 |
| 3.9 (P0, earlier templates) | 0.65 | 0.76 |

- **Planned detectable difference: δ = 0.34 significant errors per study** (80% power at σ_d = 2.0). That is about 8% of D's PILOT rate (4.36 per study).
- The realised σ_d on TEST is reported. A non-significant result is interpreted against the CI, not as evidence of no effect.

## 9. Exploratory analyses (Spec v0.8 §11.6; no α spent)

1. **Perception check first:** present and indeterminate rates per concept against CheXbert reference labels, per arm, for over-calling and misses.
2. Error category profile per arm; normal vs abnormal strata; report length.
3. **Guidance analysis:**
   - guidance-call rate and adherence per arm and decision node;
   - errors after followed vs not-followed advice;
   - D's graph-derived vs B's generic advice, described in counts.
   (Advice texts are not published; Spec v0.8 §13.8.)
4. **Optional-check activity:** how often each zoom and the classifier second read changes an evidence entry in D.
5. **Vocabulary and output-form diagnostics:**
   - `OTHER`, unmapped-concept and `not_assessed` rates;
   - Pneumonia (reference-only label) errors reported separately;
   - the CheXbert sensitivity rule and family collapse;
   - the lexical-advantage check (agreement of GREEN and RadGraph F1 directions in D vs A/B).
6. **Pipeline diagnostics** per arm: forced template, `final_check_failed` by check, `budget_floor`, `system_fail` (including recovered), coerced attributes, quality-flag codes.
7. **Headroom analysis** (the A-0 complement to RQ2):
   - P1's result reported in full (§1, item 3);
   - probe attribution (decision 0022, unchanged; k = 5, seeded) on a seeded random sample of **100 of D's TEST errors**, defined as in P1 against the CheXpert label file, not against evaluator scores (sample seed 20261130): share procedural, perception, uncertain, with Wilson CIs, by error kind and concept.

   This estimates how much of D's error a better procedure could address on TEST. It measures headroom, not causation.

## 10. Interpretation

| Result | Interpretation |
|---|---|
| D − B CI below 0, robust, no trade-off, survives matching | The frozen procedure as a whole reduces significant errors relative to the no-graph agent, by these evaluators |
| D − B CI below 0, but evaluator-dependent, phrasing-dependent, or with a trade-off | Qualified support, stated with the qualification |
| D − B CI includes 0 | No detectable difference by these evaluators at this n (§8); possible evaluator insensitivity is stated (Spec v0.8 §15) |
| D − B CI above 0 | The frozen procedure makes more significant errors than the no-graph agent; the perception check and over-calling analysis are reported first |

## 11. Claim boundaries and limitations (stated with any result)

1. **RQ2 tests the frozen procedure as a whole.** D differs from B in graph-derived advice, coverage invariants, evidence record, verifier, vocabulary, lexicon and code-rendered output (Spec v0.8 §16).
   - **The two arms differ in output form as well as procedure.** The RQ2 contrast does not isolate graph-derived guidance from template rendering (V7-11).
   - D reports only through a fixed, pre-registered finding vocabulary and phrase lexicon. On PILOT + POOL, candidate findings outside the vocabulary appear in roughly 1 in 10 to 1 in 20 reports (M2b audit).
2. **Graph-derived guidance is rarely exercised in D.** On 798 POOL studies, 212 decisions received guidance with an admissible option:
   - 206 at the heart decision, whose option leads to the support-only classifier second read, which cannot change the report;
   - 6 at lung zoom decisions.

   **D therefore behaves mostly as a fixed procedure, and RQ2 tests that procedure far more than it tests PG-style advice** (Spec v0.8 §15, "RQ2 as testing a mostly fixed procedure").
3. **Budget:** B realised about 20% more calls than D on PILOT (§3).
4. **One VLM** (MedGemma-4B), at one revision, on one hospital's data: single institution, English and adult reports assumed (Spec v0.8 §8.2, §13.11).
5. **Evaluators** are validated on human-written MIMIC-CXR reports, not on VLM-generated or template-rendered Findings. GREEN is weakest on false findings and omissions, and has no laterality category of its own beyond (c). The CheXbert count has no published radiologist alignment (Spec v0.8 §10.3, §16).
6. **Training-data overlap with the official MIMIC-CXR test split** (Spec v0.8 §20 #51), from each source's public documentation:

| Component | MIMIC-CXR in training | Official test split excluded? |
|---|---|---|
| MedGemma-4B (VLM, all text roles) | Yes: MIMIC-CXR images and reports (model card, data card; technical report §2.1.1) | **Not stated**; its MIMIC-CXR evaluation sets are not marked as unseen |
| TorchXRayVision `densenet121-res224-all` (classifier) | The weights file name lists `mimic_ch` among its datasets | Not stated |
| GREEN-RadLlama2-7b (primary evaluator) | Yes: base model pretrained on MIMIC-CXR reports; fine-tuning pairs drawn from six datasets including MIMIC-CXR (GREEN paper §3.1) | Not stated |
| CheXbert | No: trained on CheXpert reports; 687 MIMIC-CXR test reports used for evaluation only (CheXbert paper §3.2, §4.1) | Yes (not used in training) |
| RadGraph 1.0.0 | Yes: 425 train + 75 dev reports sampled from MIMIC-CXR (PhysioNet page, Methods) | Not stated |

   Overlap could inflate absolute scores. Because all arms share the VLM, classifier and evaluators, contrasts are less affected than absolute levels [interpretation, not tested]. Absolute error rates are reported with this caveat and are not compared with published benchmarks.
7. **Headroom:** P1 leans on LUNG_OPACITY, where the probe is weakest (§1).
8. **RQ1** is not tested: no claim about self-evolution is made, positive or negative (§1).
9. **No radiologist audit** (Spec v0.8 §10.4); claims refer to "automated clinical evaluators with published radiologist agreement (GREEN, RadGraph F1) and a validated report labeler (CheXbert)".

## 12. Data governance

Spec v0.8 §13 applies unchanged:
- local models only;
- keyed study hashes;
- data and run outputs outside the repository;
- aggregate results only in any release;
- no per-study examples published without a separate researcher decision under the data use agreement.

## 13. Decisions fixed by this document

| Item | Value | Basis |
|---|---|---|
| §20 #53 A-0 vs full | A-0 | Dry-run outcome (§1); decided 2026-11-28 |
| §20 #2 RQ priority | Confirmed RQ1 primary / RQ2 secondary; under A-0, RQ2 is the only confirmatory question | Supervisor, 2026-11-28 |
| TEST n (§11.5) | 279, every eligible study; δ reported as detectable difference 0.34 at 80% power (§8) | Availability; recorded departure from "n from σ_d and δ" |
| §20 #13 CONFIRM | Not run (no role under A-0) | A-0 |
| §20 #11, #12, #14, #49 (K, m, τ_c, VAL/DEV, probe use in rounds, per-run/transfer rules, compute cuts) | Not applicable | A-0 |
| §20 #50 GREEN (e)/(f) | Excluded; reason restated (§6.1) | — |
| §20 #51 training overlap | Stated per source (§11 item 6) | Public documentation |
| §20 #10 condition grammar | Frozen as implemented at the signed commit | — |
| §20 #26 advice cap | 120 tokens (as implemented) | M3 decision (M3-items) |
| §20 #39 classifier thresholds | Edema 0.60, all others 0.75 | M3-39-amend |
| §20 #42 call cap | 29 (D), 11 (B) | P0; M4-B-freeze |
| §20 #43 cross-region side inconsistency | Report only | P0: 0/50 |
| §20 #46 quality flags | Advisory | P0; M3-items |
| §20 #47 verifier LLM review | Dropped (no model call) | P0 |
| §20 #48 region-read templates | V8 with the OTHER names-no-finding rule | M3 |
| Every `DRAFT(...)` value in the code | **Adopted as final at the value implemented at the signed commit.** The markers stay in the code as provenance; changing any of them after signing is a deviation (§14) | Spec v0.8 §12.4 |
| Bootstrap | 10,000 percentile resamples over studies; seed 20261130 | Spec v0.8 §11.1 |
| Matched-calls rule | ≤ 1 call difference; ≥ 50 studies; "disappears" as in §7.4 | Spec v0.8 §9.3 (definition added here) |
| Run order on TEST | D, B, A; scored once after all three | Spec v0.8 §6.1 |

## 14. Deviations and record

- Any deviation from this document after signing is dated, explained and reported with the results, in a deviations section, whatever its effect.
- Exploratory analyses not listed here may be added. They are labelled as not pre-registered.
- Record after signing: signed commit `da3e25b6c0d40c2cf0ee9cb8500104a372eb4164` (merge of this document); signature date `2026-11-30`.

---

## Appendix A. Frozen computing and model setup (R-1b)

Recorded in every run manifest and checked against it before each TEST run.

| Item | Value |
|---|---|
| GPU | 1 × NVIDIA RTX 4000 Ada Generation (20 GB); driver 595.99.02; CUDA build of torch 12.8 |
| Python and packages (models environment) | Python 3.11.18; torch 2.9.1; transformers 4.57.6; accelerate 1.12.0; torchxrayvision 1.5.7; all others per `uv.lock` at the signed commit |
| VLM and every text role (guidance, controller, verifier) | `google/medgemma-4b-it`, revision `290cda5eeccbee130f987c4ad74a59ae6f196408`, local copy; bfloat16; no quantisation; unbatched; Gemma3ForConditionalGeneration |
| Image processor | Gemma3ImageProcessor; 896 × 896; mean and std 0.5; no pan-and-scan; 256 image tokens |
| Decoding | Temperature 0, greedy; max 1,024 new tokens; advice cap 120 tokens |
| Classifier | TorchXRayVision 1.5.7, `densenet121-res224-all`, weights SHA-256 `56524913dd16a906422e8d8b66a7a5c46be1d82eb7ac012d8103776f1aa68899`; thresholds Edema 0.60, others 0.75 |
| Quality flags | Advisory |
| Vocabulary | 1.0.0, SHA-256 `f73793887165af096b3e95e046d29f365ab9fbc926658194193a6ac1ad1958df`; first lexicon for D's reports; second lexicon (`config/lexicon_second.yaml`) for the swap analysis only |
| Report section order (D) | airway_mediastinum, lung_right, lung_left, pleura, heart, bones_soft_tissue, devices |
| Graph (D) | `seed-v1`, SHA-256 `9a3cd07681430637e4161a2b9adc8a17b16cd79aa0bb2e8433849200364f6f82`; cap 29 |
| Templates | D and A: `templates-v0.1-region-v8`, SHA-256 `eb66b747f5274e14e9dfa1681890540a9637b20fbabb387e3fa353ed3226cb5c`; B: `arm-b-v1`, SHA-256 `e7d95816f2e11859e761a95dc61a2bc97915e24360f0db9acc6874ed238cae2c`, cap 11 |
| Data | MIMIC-CXR-JPG 2.1.0, MIMIC-CXR 2.1.0; TEST manifest SHA-256 `421ed25ef876315b591f58e42dddfdbfb9a620463df3f11ec380b9ed3ffcab15` |
| Evaluators (evaluators environment: torch 2.5.1, transformers 4.40.0) | GREEN-RadLlama2-7b revision `832389d56bbd45a36bbd61dfa4f0be76e99f1dad`, SHA-256 `6de725764e83395f854fb68f3e56a7dc7fcd0b528fd74536523ac56430c3b9bb`, green_score 0.0.13, batch size 4; CheXbert `chexbert.pth` revision `6646433b3ad83a10f6e141db76d0ece44312b236`, SHA-256 `6550703c92d640e1e04d8105a7a185d76ece0f25fcbf033d292785bf22c0fde1`, `bert-base-uncased` revision `86b5e0934494bd15c9632b12f734a8a67f723594`; RadGraph 1.0.0 (PhysioNet) with radgraph 0.1.18 and its pinned PubMedBERT (decision 0015 amendment) |

## Appendix B. Sources for §11 item 6

- MedGemma: model card for `google/medgemma-4b-it` (Hugging Face), data card; MedGemma technical report, arXiv 2507.05201, §2.1.1 and Table 2.
- GREEN: model card for `StanfordAIMI/GREEN-RadLlama2-7b`; Ostmeier et al., arXiv 2405.03595, §3.1.1–3.1.2.
- CheXbert: Smit et al., arXiv 2004.09167, §3.2 and §4.1.
- RadGraph: Jain et al., arXiv 2106.14463, §4.1; PhysioNet RadGraph 1.0.0, Methods.
- TorchXRayVision: Cohen et al., arXiv 2111.00595, §2.1; library README; weights file name as distributed.
