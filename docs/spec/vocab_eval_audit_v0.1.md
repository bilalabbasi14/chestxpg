# Vocabulary and Evaluation Audit — Decision Record v0.1

**Date:** 2026-10-16
**Status:** Decision record. Researcher adopted all recommendations D1–D17 on 2026-10-16. Items marked **[CLIN]** still need clinical sign-off.
**Implements into:** `docs/methodology_spec_v0.6.md` (§4.5, §5, §7.2–7.5, §8.3, §10–11, §14–16, §20) and `docs/vocab_v0.1.yaml`.

## 0. Sources

**Read in full on 2026-10-16:**
- the four primary PDFs below;
- `docs/methodology_spec_v0.5.md`.

**Read as excerpts via Project search:**
- `P04_Yu2023_ReportGenMetrics_analysis.md`;
- `P07_GREEN_analysis.md`;
- `docs/research_questions_hypotheses_v0.4.md` §1–2.

**Not re-opened:** the claim ledger, literature-matrix rows, the GREEN PDF.

| ID | Source | Type | Location key |
|---|---|---|---|
| **S01** (provisional) | Irvin et al. 2019, *CheXpert* (arXiv 1901.07031) | Dataset + rule labeler + image models | Section names, Tables 1–3, Fig. 1–2 (no page numbers) |
| **S02** (provisional) | Smit et al. 2020, *CheXbert*, EMNLP pp. 1500–1519 | Learned report labeler | §, page, Tables 1–2, B1–B7 |
| **S03** (provisional) | Jain et al. 2021, *RadGraph*, NeurIPS D&B | Schema + dataset + extraction model | §, Tables 1–6, Fig. 2 |
| **P04** | Yu et al. 2023, *Patterns* 4:100802 | Evaluation study; RadGraph F1; RadCliQ; ReXVal | Page, Tables 1–7, Fig. 1–4 |

**Action for you:** add S01–S03 to the claim ledger with permanent IDs.

---

## 1. Source-verified facts used in the design

### S01 CheXpert

1. There are 14 observations. They were chosen from 1,000 reports reviewed by a radiologist, on prevalence and clinical relevance, following the Fleischner glossary where applicable ("Data Collection and Label Selection").
2. Pneumonia is included "despite being a clinical diagnosis" (same section).
3. The labeler extracts mentions from the **Impression** section. It classifies each mention in three rule phases: pre-negation uncertainty, negation, post-negation uncertainty ("Label Extraction").
4. Report-level aggregation:
   - positive if any mention is positive;
   - uncertain if no mention is positive and at least one is uncertain;
   - negative if at least one mention is negative;
   - blank if not mentioned;
   - No Finding is positive only if no pathology is positive or uncertain ("Mention Aggregation").
5. "Uncertain" covers both diagnostic uncertainty and ambiguous report wording, e.g. "heart size is stable" ("Mention Classification").
6. Labeler macro-F1 (Table 2):
   - mention extraction 0.948;
   - negation 0.899;
   - uncertainty 0.770.

   Lung Opacity uncertainty F1 is 0.286.
7. The best way to handle uncertain labels differs by finding ("Comparison of Uncertainty Approaches", Table 3):
   - uncertain→positive (U-Ones) is best for Atelectasis and Edema;
   - uncertain→negative (U-Zeros) is best for Consolidation;
   - "atelectasis versus consolidation" mentions were often resolved by the panel as Atelectasis-positive, Consolidation-negative.

### S02 CheXbert

1. Same 14 labels. 13 heads output {blank, positive, negative, uncertain}; the No Finding head outputs {blank, positive} (§3.1, §3.3).
2. Training labels came "from the Impression section, or other parts of the radiology report". The model was then fine-tuned on 1,000 radiologist-labeled reports with backtranslation (§3.2, §4).
3. On MIMIC-CXR (687 reports), weighted-F1 (Table 1, p. 1504; §4.4, p. 1505):
   - CheXbert 0.798 (0.775–0.816);
   - CheXpert labeler 0.743;
   - radiologist benchmark 0.805.
4. Weak classes (Table 2): Pleural Other 0.534, No Finding 0.640, Lung Lesion 0.664, Enlarged Cardiomediastinum 0.713, Lung Opacity 0.741.
5. Limitations stated by the authors (§6):
   - 512-token limit;
   - only the 14 observations;
   - No Finding can be blank when another condition is present;
   - single-radiologist ground truth for the benchmark;
   - tested on one external institution.
6. Examples in Table B6 (pp. 1514–1516):
   - "mediastinum widened" and "right hilum … more prominent" → Enlarged Cardiomediastinum positive;
   - "interval removal of PICC lines" → Support Devices negative;
   - the CheXpert labeler missed a jugular introducer.

### S03 RadGraph

1. **Entities:** Anatomy (ANAT), Observation: Definitely Present (OBS-DP), Observation: Uncertain (OBS-U), Observation: Definitely Absent (OBS-DA). **Relations:** Suggestive Of, Located At, Modify. Modifiers are entities of the same type linked by Modify; laterality such as "right" is an ANAT modifier (§3, Fig. 2).
2. The schema covers Findings and Impression sections, not clinical context or history (§3).
3. Benchmark model (Tables 3–5):

   | | MIMIC-CXR | CheXpert |
   |---|---|---|
   | NER micro-F1 | 0.94 | 0.91 |
   | Relation-extraction micro-F1 | 0.82 | 0.73 |
   | OBS-U F1 (weakest entity type) | 0.700 | 0.714 |

4. Relation κ between annotators: 0.841 (MIMIC) vs 0.397 (CheXpert) (§6.2).
5. Licence: PhysioNet Credentialed Health Data License 1.5.0 (§4.4).

### P04 Yu et al.

1. Kendall τ-b against radiologist error counts on 50 MIMIC **Impression** studies (p. 3, p. 8):

   | Metric | Total errors | Significant errors |
   |---|---|---|
   | RadGraph F1 | 0.515 | 0.531 |
   | BERTScore | 0.511 | 0.518 |
   | **CheXbert vector similarity** | **0.499** | 0.457 |
   | BLEU | 0.462 | 0.441 |

2. CheXbert vector similarity is the cosine similarity of CheXbert embeddings, chosen *instead of* 14-label F1 (p. 8).
3. RadGraph F1 (p. 9):
   - entities match on exact tokens and entity label;
   - relations match on both endpoint entities and relation type;
   - score = mean of entity F1 and relation F1.

   The checkpoint comes from PhysioNet.
4. CheXbert-selected oracle reports had more location errors than BLEU-selected ones: 0.227 vs 0.113 per report (p. 4).
5. RadCliQ: τ 0.615 (0.450–0.749) on 40 held-out points (Table 4, p. 7).

---

## 2. Audit of `methodology_spec_v0.5.md`

| # | Location | Finding | Fixed in v0.6 |
|---|---|---|---|
| **A1** | §10.3, §16 | τ = 0.499 attributed to CheXbert 14-label FP/FN; it belongs to CheXbert **vector similarity** (P04 pp. 3, 8). No published alignment figure exists for label-disagreement counts. (`P04_Yu2023_ReportGenMetrics_analysis.md` records the attribution correctly; the error was introduced at spec level.) | §10.3, §16 |
| A2 | §4.1 | "14 + devices" double-counts Support Devices; No Finding and Pneumonia are treated as ordinary findings | §4.5 |
| A3 | §4.1 | `presence` and `certainty` overlap | §4.1 `assertion` |
| A4 | §4.1, §5.5 | `not_assessed` exists only at region level; no concept-level state | §4.1, §4.5 |
| A5 | §5.5 | Writer behaviour for `not_assessed` unspecified | §4.5, §5.5 |
| A6 | §7.2 | Finding→region table undefined; no inverse label map | §7.2; vocabulary inverse map |
| A7 | §8.3 | Strata depend on No Finding, CheXbert's weakest head | §8.3 |
| A8 | §5.3, §7.5 | Uncertain rule unfixed; hedging could game the gate | §7.5 (D6) |
| A9 | §11.1 | Robustness rule lacks a sign convention | §11.1 |
| A10 | §7.3 | Vocabulary and mappings missing from the never-editable list | §7.3 |
| A11 | §12.1, §14 | Checkpoint access and licences not checked | §12.1, M1, §15 |
| A12 | §5.3 | Lexicon → evaluator class mapping unknown | §4.5 round-trip test, M2b |
| A13 | §3.2, §7.3 | Region question sets undefined | §3.2 |
| A14 | §10.2 | Laterality indicator relies on unvalidated side extraction | §10.2 (noted) |

---

## 3. Decisions (adopted 2026-10-16)

| # | Decision | Adopted rule | Basis | Clinical sign-off |
|---|---|---|---|---|
| D1 | Gate justification | Keep CheXbert labels as the gate; justify by labeling accuracy (S02 Table 1); state the alignment gap | A1 | — |
| D2 | Internal concept layer | Own concept IDs, mapped many-to-one to CheXpert labels | S01, S02 §3.1 | — |
| D3 | Negatives in the report | State only for explicitly assessed concepts on the pertinent-negative list. Draft list: pneumothorax, pleural effusion, consolidation, cardiomegaly | Design | **[CLIN]** |
| D4 | `not_assessed` regions | Fixed limitation sentence; never written as normal | Design | — |
| D5 | No Finding | Derived `study_normal` flag; never written; excluded from the gate | S01 aggregation; S02 Table 2, §6 | — |
| D6 | Uncertain in gate | Primary: uncertain = asserted. Sensitivity: uncertain = not asserted | S01 Table 3; A8 | — |
| D7 | Pneumonia | Not assessed, not written, excluded from the gate; reported via GREEN | S01 | **[CLIN]** |
| D8 | Opacity family | Generic parent + children; gate scores labels separately; family-collapse sensitivity analysis | INV | — |
| D9 | Extension concepts | Candidates activated only after a PILOT + POOL frequency audit + clinical approval | Design | **[CLIN]** |
| D10 | Attribution | Owner region per concept; secondary regions may record | Design | **[CLIN]** (owner choices) |
| D11 | Strata | Abnormal = any of 12 pathology labels positive or uncertain in the reference | S02 Table 2 | — |
| D12 | Question format | Findings list over the region's concepts + `OTHER`; yes/no only for pertinent negatives | [HYP] fewer binary prompts → fewer false positives | — |
| D13 | Severity | Per-concept ordinal scales, no numeric thresholds; none active until approved | Design | **[CLIN]** |
| D14 | Lexicon round-trip test | Run CheXbert and RadGraph on every template phrase before freezing; never tune to scores | A12 | — |
| D15 | Freeze | Vocabulary and mappings frozen at M2b; never editable by evolution | Design | — |
| D16 | RadGraph access | Check at M1; if unavailable, drop RadGraph F1 and use CheXbert-only robustness | S03 §4.4 | — |
| D17 | Region scope | Hila → airway/mediastinum; costophrenic angles and diaphragm → pleura; visible upper abdomen → bones/soft tissue | Design | **[CLIN]** |

---

## 4. Effect on the research questions

- **RQ1 and RQ2 wording and outcomes:** unchanged.
- **RQ1:** D and F share the frozen vocabulary, so it does not differ between the conditions compared.
- **RQ2:** the vocabulary is one more component bundled into the graph procedure (spec §16).
- **Claim boundary to add:** "results concern a procedure that reports through a fixed, pre-registered finding vocabulary".

---

## 5. Still requiring investigation

1. CheXbert checkpoint source and licence; RadGraph credentialed access.
2. Whether CheXbert co-labels Lung Opacity when a child concept is mentioned, and how it reads "probable" phrasing (round-trip test).
3. What "Pleural Other" covers in the labeler.
4. CheXbert behaviour on IU **Findings** text.
5. How often IU references state negatives (PILOT audit). This affects the D3 trade-off.
6. GREEN τ values and table locations, to be checked against the P07 PDF.

---

## 6. Proposed claim-ledger entries (for you to add or verify)

| Proposed claim | Source | Location |
|---|---|---|
| CheXbert weighted-F1 0.798 vs CheXpert labeler 0.743 and radiologist benchmark 0.805 (MIMIC-CXR, 687 reports) | S02 | Table 1, p. 1504 |
| τ = 0.499 / 0.457 belongs to CheXbert *vector similarity*, not label F1 or FP/FN counts | P04 | p. 3, p. 8 |
| RadGraph F1 = mean of entity and relation F1, exact token + label matching | P04 | p. 9 |
| RadGraph checkpoint distributed under PhysioNet Credentialed Health Data License 1.5.0 | S03; P04 | §4.4; p. 9 |
| Optimal uncertain-label treatment differs by finding | S01 | Table 3, Analysis |
