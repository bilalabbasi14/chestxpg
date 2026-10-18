# Technical Methodology and Experimental Protocol — Specification v0.6

**Project:** Adapting Procedural Graphs (PG) to chest X-ray (CXR) findings generation with a fixed VLM ("Version A", hybrid design, strict acceptance gate)
**Date:** 2026-10-16
**Status:** Methodology. Supersedes `docs/methodology_spec_v0.5.md` (v0.1–v0.5 kept unchanged). Aligned with `docs/research_questions_hypotheses_v0.4.md`. Companion files: `docs/vocab_v0.1.yaml` (canonical vocabulary, draft) and `docs/vocab_eval_audit_v0.1.md` (source analysis and decision record D1–D17). Items marked **[DECISION]** need your (or your supervisor's) approval before pre-registration; items marked **[CLIN]** are researcher-approved but still need clinical sign-off.

**What changed from v0.5** (researcher decisions, 2026-10-16: all recommendations D1–D17 in `docs/vocab_eval_audit_v0.1.md` adopted)
1. **Gate evidence corrected (A1).** v0.5 cited τ = 0.499 (P04, p. 3) for CheXbert 14-label FP/FN. That τ belongs to CheXbert **vector similarity** (P04 pp. 3, 8). No published radiologist-alignment figure exists for label-disagreement counts. The gate stays CheXbert labels (option a), now justified by labeling accuracy (CheXbert weighted-F1 0.798 vs radiologist benchmark 0.805, S02 Table 1) with the alignment gap stated (§10.3, §16).
2. **Canonical vocabulary introduced (§4.5, new).** Our own concept IDs; the 14 CheXpert labels are a many-to-one **mapping target**, not the internal schema. Defined in `docs/vocab_v0.1.yaml`.
3. **Assertion states replace presence + certainty (§4.1, §4.5).** `present_definite | present_probable | indeterminate | absent`, plus `not_queried`, `not_assessed` (internal) and `not_mentioned` (report level). `absent` may only come from an explicit negative answer.
4. **Writer rules (§5.1, §5.5):** negatives stated only for pertinent-negative concepts that were explicitly assessed; `not_assessed` regions produce a fixed limitation sentence; a **negative-provenance check** is fixed in every final-check variant.
5. **Gate scoring fixed (§7.5):** 12 CheXbert labels (No Finding and Pneumonia excluded); positive and uncertain both count as "asserted" (primary), opposite rule as sensitivity. Prevents gate gains from hedging.
6. **Attribution by owner region (§7.2)**; strata defined without No Finding (§8.3); robustness-rule sign convention (§11.1).
7. **Vocabulary, crosswalk, question sets, lexicon and evaluator mappings are never editable by evolution (§7.3)** and are frozen before M7.
8. **Region coverage scope extended in writing, not in nodes (§3.2) [CLIN]:** hila → airway/mediastinum; diaphragm and costophrenic angles → pleura; visible upper abdomen → bones/soft tissue.
9. **New checks and measures:** lexicon round-trip test (M3), negative-provenance unit test, `OTHER` rate, limitation-sentence rate, family-collapsed and uncertain-rule sensitivity analyses (§10.2, §11.6, §14).
10. **Access risk recorded:** the RadGraph checkpoint is distributed under a PhysioNet credentialed licence (S03 §4.4; P04 p. 9). Check at M1; fallback in §15.
11. **New threats (§16):** lexical advantage of canonical phrasing; vocabulary as an additional bundled component of arms D/F; narrowed reporting scope.

Earlier change summaries (v0.1–v0.5) are in the change log at the end; full "what changed" sections remain in `docs/methodology_spec_v0.5.md` and earlier files.

---

## 0. Basis, scope and labels

### 0.1 Documents this specification is built on

| Document | Used for | Read |
|---|---|---|
| `docs/research_questions_hypotheses_v0.4.md` | RQ1, RQ2, H1, H2, terms, controls C1–C14, analysis plan, four-arm design, excluded experiments, claim boundaries. **Treated as the current research question**; its open items are carried into §20 | Written 2026-10-15; §1–2 re-checked 2026-10-16 |
| `docs/methodology_spec_v0.5.md` | Base for this revision (v0.1–v0.4 earlier bases) | Full, 2026-10-16 |
| `docs/vocab_v0.1.yaml` | Canonical vocabulary, crosswalk, lexicon, evaluator mappings | Written 2026-10-16 |
| `docs/vocab_eval_audit_v0.1.md` | Analysis of S01–S03 and P04 for vocabulary/evaluation; audit items A1–A14; decisions D1–D17 | Written 2026-10-16 |
| **S01** CheXpert (Irvin et al., 2019) | Label set, labeler rules, uncertainty conventions | Full PDF, 2026-10-16 |
| **S02** CheXbert (Smit et al., EMNLP 2020) | Labeler outputs, accuracy, limitations | Full PDF, 2026-10-16 |
| **S03** RadGraph (Jain et al., NeurIPS D&B 2021) | Entity/relation schema, extraction accuracy, licence | Full PDF, 2026-10-16 |
| P04 Yu et al. 2023 (primary PDF) | τ values, RadGraph F1 definition, RadCliQ | Full PDF, 2026-10-16 |
| `P07_GREEN_analysis.md` | GREEN categories and behaviour (via project analysis, not the PDF) | Excerpts, 2026-10-16 |
| `procedural_graphs_analysis.md` | PG mechanisms, parameters and limitations cited as "PG §…" | Full, 2026-10-13 |
| `docs/versionA_reassessment_v0.1.md` | Probe attribution, component list, edit grammar, safeguards, fallbacks | Full, 2026-10-13 |
| `docs/03_fit_assessment_cxr_vs_procedural_graphs.md` | PG assumption fit (G1–G13), problems R1–R12, control ladder | Full, 2026-10-13 |
| `docs/feasibility_audit_v0.1.md` | Resource unknowns, pilot logic | Full, 2026-10-13 |
| `literature_matrix.csv` | Dataset, evaluator and error-type facts for P01–P15 | Full, 2026-10-13 |

S01–S03 are **provisional IDs** for supplementary sources outside the P01–P15 corpus; add them to the claim ledger before citing in the proposal.

**Not re-opened:** the PG PDF, the GREEN PDF, T1–T8 syntheses, the claim ledger. Claim IDs (C-Pxx-yy) are carried over and **not re-verified**.

### 0.2 Labels

| Label | Meaning |
|---|---|
| **[PROJ]** | Established in an existing project document (file and section given) |
| **[SRC]** | Verified in a primary source read for this version (location given) |
| **[DESIGN]** | Proposed specification; needs review |
| **[HYP]** | Expectation that the experiment tests |
| **[UNKNOWN]** | Not determinable from accessible sources; must be checked |
| **[DECISION]** | A choice that must be fixed before pre-registration |
| **[CLIN]** | Researcher-approved; clinical sign-off still required |
| ⚠ | Carried fact to confirm before citing in the proposal |

### 0.3 Analysis of RQ v0.2 — issues the methodology must resolve

| # | Issue in v0.2 | Why it matters | Resolution in this spec |
|---|---|---|---|
| I1 | RQ1 says it tests "**Procedural Graphs'** validation-gated self-evolution" and "mirrors" PG Mode 1 vs Mode 3. The evolution here departs from PG in three places: the refiner input, the gate and the edit space. | A reviewer can object that PG's own self-evolution was not tested. | §1.3. **Decided (2026-10-16):** "PG-style … adapted". |
| I2 | H1 requires "the same direction in at least two of three runs", but "direction" is not defined. | Without a definition, the stability criterion cannot be checked. | §11.2: run r improves if its point estimate of mean(F_r − D) < 0. Per-run CIs are reported but not required to exclude 0. |
| I3 | H1 contradiction #4 refers to "a significant increase in another error category" without naming the test. | Four categories means four tests. | §11.3: paired bootstrap per category, Holm-adjusted across the four categories. |
| I4 | "Validation-to-test transfer" is a new secondary outcome with no stated metric. | Overfitting criterion H1-#2 depends on it. | §11.4 defines Δ_VAL, Δ_CONF and Δ_TEST per run, and a transfer ratio. |
| I5 | With M removed, the evolved graph receives development-set failure information and validation selection; the seed receives neither. | Any gain could come from "revising with failure information" rather than from the evolution procedure. | §16 states the threat. The claim boundary follows RQ §9. M stays specified in Appendix A. |
| I6 | Two contrasts at α = 0.05 each, with no correction. | Family-wise error across the two questions is about 0.10. | Accepted as stated; stated explicitly in the pre-registration (§11.1). |
| I7 | Splits "by patient". | Whether IU X-Ray exposes patient identifiers is **[UNKNOWN]**. | §8.4 fallback: split by study and state the limitation. |
| I8 | 2,000–3,000 test study-runs. | 6 test systems × n gives 2,100 at n = 350 and 3,000 at n = 500. | Consistent; §12.2. |

---

## 1. Architecture overview

### 1.1 Design principles [DESIGN]

1. **The VLM is a fixed perception instrument.** One open VLM, fixed version, quantisation and decoding; never fine-tuned. It answers narrow, structured questions about an image or a crop.
2. **The procedural graph is the only thing that differs between the seed and evolved conditions.** Prompts for shared node types, tools, models, call cap, verifier rules and the canonical vocabulary are identical.
3. **Hybrid control, defined by invariants** (project memory; v0.3 decision).
   - *Guaranteed functions* are enforced by four invariants that every graph, seed or evolved, must satisfy (§3.4):
     - every region is assessed on every path;
     - verification happens before the report;
     - the report is written only from evidence;
     - a final check runs.
   - In the **seed graph** these are realised as a backbone in a fixed order: image-quality check, region-by-region review, evidence verification, report generation, final check (§4.4). Evolution may restructure the backbone as long as the invariants hold.
   - *Optional check* nodes (zoom/crop re-read, second read by a classifier, repeated probe) are chosen at **decision points** in PG's two-step way (v0.4):
     - a **guidance LLM** turns the local 2-hop subgraph and the recent trajectory into written advice;
     - a **controller** reads the advice and selects one action. It may select only actions the graph makes admissible.
4. **Reports are written only from a structured evidence record**, never directly from the image. Every report statement is traceable to a node and a model call.
5. **Evolution edits only the graph**, offline, between rounds. It works from aggregated failure statistics, using edit sets of any size drawn from a typed edit grammar. Changes are accepted only if they pass the invariant validator and the strict gate. Prompt templates, models and the vocabulary are never evolved.
6. **One canonical internal vocabulary, mapped one-way to evaluators (v0.6).** The graph, VLM schemas, evidence record and writer use the concept IDs in `docs/vocab_v0.1.yaml`. Evaluators always score **report text against reference text**, for every arm; no evaluator reads the internal evidence record (§4.5, §10).

### 1.2 Where this design follows and departs from PG (inference and evolution)

| PG mechanism [PROJ: PG §C] | This design | Relation | Consequence for claims |
|---|---|---|---|
| G = (V, R, E, Φ); edge text condition / guidance / pitfalls (§C1–C3) | Same object. Conditions are **structured predicates** over the state; guidance/pitfalls are free text from a whitelist grammar | Adapted | Relation labels kept for compatibility. PG does not show them to its guidance model (§C3), so no claim is made about them |
| Locate by exact match of last action; 2-hop out-neighbourhood; full-graph fallback (§C5) | Executor always knows the current node; 2-hop neighbourhood (h = 2) extracted deterministically; no fallback needed | Simplified | PG's fallback failure mode (full-graph guidance hurt ALFWorld, PG Table 3) cannot occur |
| Separate guidance-LLM call Ψ per step: reads 2-hop subgraph, query and last w = 3 steps; writes advice appended to the solver prompt (§C5) | **Retained (v0.4).** A separate guidance-LLM call reads the 2-hop subgraph, a state summary and the last 3 steps, and writes advice. The controller sees the advice, not the graph, as PG's solver does | **Same** | Uses a guidance prompt adapted from PG App. B.5 |
| Ψ called at every solver step | Ψ called only at decision points with > 1 admissible action | Minor departure | Fewer calls than PG |
| Advice is free text | Free text plus a final line `Suggested action: <id or none>` | Minor departure | Needed to measure advice adherence (§10.2) |
| Soft integration into a ReAct solver; no action masking (§C5, G10) | Controller's action space **masked to graph-admissible actions**; invariant-guaranteed steps enforced by the executor | **Departure** | Results speak to PG-style guidance inside a topology-constrained, safety-enforced procedure. A pure soft-guidance arm stays excluded (RQ v0.4 §8.3) |
| Refiner contrasts high/low-scoring raw traces (§C9) | Refiner sees **aggregated, text-free failure statistics** | **Departure** (leakage control) | Less information than PG's refiner; may reduce edit quality [HYP] |
| Free add/delete of nodes and edges, several per round (§C8) | Edit set of any size per round (no cap). Edits are typed (§7.3). Protection is by invariants | **Partial departure** | Edit *content* restricted to executable types |
| Structural validator, cycle policy (§C10.1) | Kept, plus schema, grammar, vocabulary and content linter | Extended | — |
| Gate: S_val(cand) ≥ cached S_val(incumbent), ties accepted (§C10.2) | Paired, margin-calibrated, multi-category; ties rejected | **Replaced** | Only the strict, calibrated version is ours |
| Rejection memory (§C10.3) | Kept | Same | Not ablated, as in PG |
| Expert initialisation + iterative gated evolution (Mode 3, §C4) | Clinically informed seed + iterative gated evolution | Same structure | See §1.3 |
| Text-only tasks (§D6) | Image enters only through VLM node outputs and the classifier | New domain | Graph and refiner never see pixels (G6) |
| Free-text task outputs | Findings expressed through a frozen canonical vocabulary + controlled `OTHER` (v0.6) | **New** | Results apply to a vocabulary-constrained procedure (§16) |

### 1.3 Fidelity of the RQ1 comparison to PG's Mode 1 vs Mode 3

| Aspect | PG Mode 1 vs Mode 3 [PROJ: PG §C4, §F2] | This study | Match? |
|---|---|---|---|
| Starting point | Expert prior | Clinically informed seed graph | ✓ |
| Evolution schedule | Iterative between batches; graph frozen at test | Same | ✓ |
| Held-out test never used in evolution | Yes | Yes | ✓ |
| Refiner input | Raw high/low-scoring trajectories (tail-truncated) | Aggregated, text-free statistics | ✗ |
| Edit space | Free topology and attribute edits, several per round | Typed edits, any number per round, under four invariants; vocabulary fixed | Partial |
| Gate | ≥ against cached score, ties accepted | Paired, margin, category guards, ties rejected | ✗ |
| Guidance generation | Separate Ψ call from 2-hop subgraph + trajectory | Same (v0.4), at decision points only | ✓ |
| Action integration | Soft: solver may take any action | Masked to admissible actions; invariant steps enforced | ✗ |
| Repetitions | One run per mode | Three evolution runs | Stronger |
| Test size | MultiChallenge n = 56; HotpotQA n = 1,000 | Power-based n | Stronger |
| PG's own result | MultiChallenge: Mode 3 92.86 vs Mode 1 58.93. HotpotQA F1: Mode 3 76.34 vs Mode 1 76.61 | To be measured | — |

**Reading** [DESIGN]: structurally the same as Mode 1 vs Mode 3; the evolution mechanism is adapted (refiner input and gate fully, edit space partially). RQ1 tests **PG-style self-evolution as adapted for CXR**.

**Decided (2026-10-16):** RQ1 is worded as "PG-style validation-gated self-evolution, adapted from Procedural Graphs". This table belongs in the proposal's method section. PG's mixed Mode 3 vs Mode 1 evidence belongs in the expected-effect statement.

---

## 2. Roles of the components

| Component | Model / code | Sees | Produces | Never does |
|---|---|---|---|---|
| **VLM (perception)** | One open VLM, 4–8B [DECISION, §12.1] | Full frontal image **or** a deterministic crop, plus one node question generated from the region's concept set (§4.5) | Constrained JSON validated against a schema **generated from the vocabulary**: concept ID (or `OTHER`), assertion, side, zone, severity | See other regions' answers, the reference, the graph or the draft report |
| **Guidance LLM (Ψ; v0.4)** | Same local text LLM, temperature 0 (PG §D3) | Arms D/F: serialised 2-hop subgraph, state summary (concept IDs and assertion states), last 3 steps. Arm B: generic tool descriptions instead of the subgraph | Free-text advice (length-capped) + `Suggested action: <id or none>` | See the image or reference; choose the action itself; assert findings |
| **Controller (PG's solver role)** | Same local text LLM, temperature 0 | State summary, the advice, the admissible action list, remaining budget. **Not** the graph | One action from the admissible set, with a one-line reason | Assert or change findings |
| **Procedural graph** | JSON object + deterministic executor | — | Node structure and order (subject to invariants), admissible optional actions and conditions, verifier/final-check variants, advice text, loop bounds | Contain patient or finding-prevalence content (linter); reference concepts outside the vocabulary |
| **Second-read classifier** | Off-the-shelf CXR classifier (candidate: TorchXRayVision ⚠ [PROJ: feasibility audit §3 G5]) | Full image | Per-label probabilities, mapped to concept IDs through a fixed table [DECISION] | Write text |
| **Crop tool** | Code (fixed geometry) | Full image | Region crops | Any learned processing |
| **Evidence verifier** | Code rules + one text-LLM call | Evidence record | Conflict flags; resolved or `indeterminate` entries | Add an entry; create `absent` |
| **Report writer** | Text LLM (same as controller) constrained to the frozen lexicon | Evidence record only | Findings section | See the image; state a negative not allowed by §4.5; write "no finding" |
| **Final checker** | Code + text LLM | Report + evidence record | Pass/fail per check; at most one regeneration | Use the reference |
| **Refiner (evolution only)** | Same local text LLM [DECISION] | Aggregated failure statistics, current graph, edit grammar, rejection memory | One edit set per round (any size), as typed JSON | See report text, references, study IDs; edit the vocabulary |
| **Gate and test evaluators** | Different evaluators (§10) | Generated report **text** + reference **text** | Error counts by category | Run at inference; read the evidence record |

The VLM never sees earlier answers, so second reads are independent. Anchored re-reads would hide confident errors (C-P13-05 [PROJ]).

---

## 3. Graph representation

### 3.1 Schema [DESIGN]

```json
{
  "graph_id": "seed-v1",
  "parent_id": null,
  "schema_version": "1.1",
  "vocabulary_version": "vocab-1.0.0 (frozen; sha256 recorded)",
  "cycle_policy": {"allow_cycles": true, "max_revisits_per_node": 1},
  "coverage_list": ["airway_mediastinum", "lung_right", "lung_left", "pleura",
                    "heart", "bones_soft_tissue", "devices"],
  "budget": {"max_calls": "<set from P0>", "reserved_for_guaranteed": "<computed>"},
  "nodes": [
    {
      "id": "assess_pleura",
      "type": "ASSESS_REGION",
      "covers": ["pleura"],
      "operation": "vlm_query",
      "input": "full_image",
      "prompt_template": "assess_region:pleura",
      "output_schema": "region_findings_v2:pleura",
      "max_calls": 2
    },
    {
      "id": "verify",
      "type": "VERIFY_EVIDENCE",
      "variant": "V1_independent_support"
    }
  ],
  "edges": [
    {
      "source": "assess_pleura",
      "target": "zoom_pleura_left",
      "relation": "TRIGGERS",
      "condition": "any(e.concept=='PLEURAL_EFFUSION' and e.side in ['left','bilateral'] and e.assertion=='indeterminate')",
      "guidance": "Re-examine the left costophrenic region on the left-hemithorax crop before recording.",
      "pitfalls": "Do not change an entry unless the re-read is independent and agrees with another source."
    }
  ]
}
```

### 3.2 Node library [DESIGN]

| Type | In seed? | Protected by | Operation | Calls | Output |
|---|---|---|---|---|---|
| `START`, `END` | yes | Structure | — | 0 | — |
| `QUALITY_CHECK` | yes | **Not protected** (removable or conditional) | VLM: projection, rotation, inspiration, penetration, obscuring artefacts | 1 | `quality_v1` |
| `ASSESS_REGION` | yes, one per region | I1 (coverage) | VLM on full image or a side/zone crop. `covers` lists 1+ regions; the template asks **every** covered region's full question set (from the vocabulary) | 1 (+1 parse retry) | `region_findings_v2:<covers>` |
| `DECIDE` | yes | — | If > 1 admissible action: guidance LLM writes advice, then controller chooses among admissible actions or `proceed`. If only `proceed`: no calls | 0 or 2 | advice text, action id |
| `ZOOM` | optional | — | VLM on a fixed crop; one targeted question about one concept; prior answer not shown | 1 | `targeted_answer_v2` |
| `SECOND_READ` | optional | — | Classifier on full image, fixed per-label thresholds | 1 tool call | label probabilities → concept IDs |
| `PROBE` | optional | — | Same targeted question k times, temperature > 0 | k | answer distribution |
| `RECORD` | yes (implicit) | Executor | Code: merge into evidence record (incl. bilateral merge, §4.5) | 0 | — |
| `VERIFY_EVIDENCE` | yes | I2 (existence); variant evolvable (§5.4) | Code rules + 1 LLM call | 1 | flags, resolutions |
| `GENERATE_REPORT` | yes | I3 (evidence-only input; not evolvable) | Text LLM from evidence record, frozen lexicon | 1 | findings text |
| `FINAL_CHECK` | yes | I4 (existence and minimum checks); variant evolvable (§5.5) | Code + 1 LLM call | 1 (+0–1 regeneration) | pass/fail |

**Template library (fixed; never evolved)** [DESIGN]. Every node configuration that evolution can produce has a pre-written, pre-tested prompt template, written on PILOT before evolution starts:
- single-region templates `assess_region:<region>` for each of the 7 regions. Each region's **question set** is generated from the vocabulary (`regions.<r>.question_set` in `vocab_v0.1.yaml`): (a) a structured findings list constrained to the region's concepts plus `OTHER`; (b) explicit yes/no questions only for the region's pertinent-negative concepts (decision D12);
- multi-region templates for the merges allowed by the grammar (§7.3), built by **taking the union of the covered regions' question sets**, so a merge never drops a question (hollow-coverage safeguard);
- side-crop variants for regions with a side (lungs, pleura), whose output schema restricts `side` to the crop's side.

Evolution chooses *which* template a node uses by changing its `covers` and `input`. It never writes or edits template text or question sets.

**Region list and coverage scope** [DECISION; scope extensions are **[CLIN]** (D17)]:

| Region | Coverage scope (written into the region template) |
|---|---|
| airway_mediastinum | Trachea, mediastinal contours, **hila** (v0.6) |
| lung_right / lung_left | Lung parenchyma of the patient-side hemithorax, incl. apex and base |
| pleura | Pleural spaces, **costophrenic angles and diaphragm** (v0.6) |
| heart | Cardiac size and contour |
| bones_soft_tissue | Ribs, clavicles, spine, shoulders, chest-wall soft tissue, **visible upper abdomen** (v0.6) |
| devices | Tubes, lines, implanted devices |

RadAgents uses an ABCDE scheme [PROJ: versionA §4.2 ⚠]. **The coverage list is fixed.** Evolution can change how regions are grouped, ordered and read, but it can never remove a region from coverage (invariant I1). I1 guarantees that **regions** are examined; it does not guarantee that every possible finding is asked about (§16).

**Crop geometry and laterality** [DESIGN]: crops are fixed fractions of the image (hemithoraces, zones, costophrenic angles). On a standard frontal radiograph, **the patient's right is on the viewer's left**. Crops are named by *patient* side, and a unit test asserts the mapping. P0 manually checks display orientation on a sample [UNKNOWN: prevalence of flipped images in IU X-Ray].

### 3.3 Condition language [DESIGN]

Conditions are predicates over the state in a restricted expression language: comparisons, `any/all/count` over evidence entries (fields: `concept`, `assertion`, `side`, `zone`, `severity`, `source_node`, `support`), region status, and budget checks. Concept literals must be IDs in the frozen vocabulary. No LLM evaluates conditions.
- **Why:** routing stays deterministic and auditable, and evolution cannot exploit LLM noise in condition evaluation.
- **Cost:** some clinically natural conditions are inexpressible.

The predicate vocabulary is fixed in the pre-registration.

### 3.4 Invariants checked on every graph [DESIGN; v0.3; extends PG §C10.1]

The validator runs every check below on every candidate graph, before the gate. A candidate failing any check is rejected and goes to rejection memory with the failing check named.

**A. Guaranteed-function invariants:**

| # | Invariant | Formal check |
|---|---|---|
| **I1 Coverage** | Every region on the coverage list is assessed on **every** path | For each region ρ and each START→END path p: some `ASSESS_REGION` node on p has ρ ∈ `covers`. Edges into `ASSESS_REGION` nodes must be unconditional |
| **I2 Verification before report** | Every path into `GENERATE_REPORT` passes a `VERIFY_EVIDENCE` node after the last `ASSESS_REGION` on that path | Path check |
| **I3 Evidence-only report** | `GENERATE_REPORT`'s input is the evidence record only | Node type fixed; schema has no image input field for this type |
| **I4 Final check** | Every path from `GENERATE_REPORT` to END passes a `FINAL_CHECK` whose variant includes at least traceability, contradiction and negative-provenance checks (v0.6) | Path check + variant whitelist (§5.5) |

**B. Structural and safety checks:**
1. Valid JSON; node, relation, template and variant identifiers from fixed vocabularies.
2. Endpoints exist; every node reachable from `START` and has a path to `END` (PG §C10.1).
3. Optional nodes only on edges leaving `ASSESS_REGION` or `DECIDE`.
4. Cycles only through optional nodes; `max_revisits_per_node` ≤ 1.
5. Worst-case path call count ≤ call cap.
6. Every condition parses and references defined state fields only.
7. Every `ASSESS_REGION` node's (`covers`, `input`) combination has a template in the library.
8. Content linter passes on all edge text (§7.4).
9. **(v0.6)** Every concept ID in conditions, `ZOOM`/`PROBE` parameters and edge text is an **active** concept in the frozen vocabulary, and the graph's `vocabulary_version` hash matches the frozen file.

**Implementation note:** graphs are small (≈ 10–25 nodes); invariants are checked by explicit path enumeration. Unit tests (M3) include one hand-made violating graph per invariant.

**Runtime counterpart:** a node can still fail at run time (e.g., parse failure → `not_assessed`). That does not violate I1, which is a property of the graph. It is reported through the region-coverage process measure.

---

## 4. State tracking, node behaviour and transition logic

### 4.1 State object [DESIGN; revised v0.6]

```text
State
  study_id (hashed), split, arm, graph_id, vocabulary_version
  image_ref, crops{}                      # file hashes
  quality {projection, rotation, inspiration, penetration, flags[]}
  regions{region: {status: pending|assessed|not_assessed, n_calls,
                   queried_concepts[], not_assessed_concepts[]}}
  evidence[]: EvidenceEntry
  conflicts[]: {entry_ids, type, status: open|resolved|downgraded}
  budget {calls_used, calls_reserved, tokens_in, tokens_out}
  path[]: {step, node_id, action, call_id, outcome}
  derived {study_normal: true|false|undetermined}   # replaces "No Finding" (§4.5)
  report {text, version, sentences[]: {text, entry_ids[], kind: finding|negative|limitation},
          final_check{coverage, traceability, contradiction, laterality, negative_provenance}}

EvidenceEntry
  entry_id
  concept: <active concept ID> | OTHER
  other_text: <=8 tokens, linted (only if concept == OTHER)
  assertion: present_definite | present_probable | indeterminate | absent
  side: right | left | bilateral | midline | n/a     # allowed values per concept
  zone: upper | middle | lower | diffuse | n/a        # allowed values per concept
  severity: <concept-specific ordinal> | n/a          # D13; n/a until a scale is approved
  region: <region where recorded>
  source_node, input: full | crop:<name>, call_id
  support[]: {source: vlm_full | vlm_crop | classifier | probe, agrees: bool}
```

v0.5's separate `presence` and `certainty` fields are replaced by one `assertion` field, removing meaningless combinations (audit A3). `absent` entries exist only for concepts that were explicitly asked (§4.5).

### 4.2 Node contract [DESIGN]

Each node implements `run(state) → (state', outcome)`. It:
- reads only its declared inputs;
- writes only its declared fields;
- logs every model call (§12.3);
- returns `ok | parse_fail | refused | budget_exhausted | error`.

### 4.3 Transition logic

```text
execute(graph, study):
  s = init_state(study); node = START
  while node != END:
      outcome = node.run(s)
      handle_failure(outcome, s)                  # §5.2
      if node.type == DECIDE:
          A = admissible_actions(graph, node, s)  # out-edges with true condition and
                                                  # affordable non-reserved budget, + "proceed"
          if |A| == 1: action = only(A)           # no guidance, no controller call
          else:
              # Step 1 - PG guidance (Psi): graph-derived advice
              g_ctx  = serialize(local_subgraph(graph, node, h=2),      # edge text, hop-grouped
                                 s.summary(), s.path[-3:])              # w = 3
              advice = guidance.generate(g_ctx)       # free text + "Suggested action: <id|none>"
                                                      # failure -> advice = "", logged
              # Step 2 - controller (PG's solver role): sees advice, not the graph
              c_ctx  = (s.summary(), advice, A, s.budget)
              action = controller.choose(c_ctx, A)    # invalid -> "proceed", logged
              log(advice, suggested=parse_suggested(advice), chosen=action)
          node = target(action)
      else:
          node = next_unconditional_or_triggered(graph, node, s)   # deterministic
  return s.report
```

- h = 2 and a window of 3 recent steps follow PG (§C5) [PROJ].
- **Guidance prompt** [DESIGN]: adapted from PG App. B.5 (p. 22). Advice may recommend *procedure* only; a post-check flags advice containing finding assertions (any active concept display name or synonym paired with an assertion phrase), which is logged and discarded. Advice length capped (e.g., 120 tokens) [DECISION].
- **Serialisation:** as in PG, hop-grouped edge text without relation labels (PG §C3).
- `TRIGGERS` edges from `ASSESS_REGION` fire deterministically when their condition holds; edges into `DECIDE` make a check *advised*. Which form a check takes is evolvable (edit E3).

### 4.4 Seed backbone and what evolution may change

**Seed graph backbone:**

`START → QUALITY_CHECK → [ASSESS_REGION_i → RECORD → (triggered checks) → DECIDE_i]×7 → VERIFY_EVIDENCE(V1) → GENERATE_REPORT → FINAL_CHECK(F1) → END`

[DECISION] Default: one decision point per region, skipped when only `proceed` is admissible.

| Allowed change | Invariant that still holds |
|---|---|
| Two lung nodes merged into one `covers: [lung_right, lung_left]` node (union question set) | I1 |
| Pleura split into left and right nodes on patient-side crops | I1 |
| Regions reordered (e.g., heart first) | I1 |
| `QUALITY_CHECK` removed or made conditional | No invariant protects it |
| Verifier switched from V1 to V2 | I2 |
| Final check switched from F1 to F2 (flag only, no regeneration) | I4 |

| Rejected change | Invariant / check broken |
|---|---|
| Delete the heart node with nothing else covering the heart | I1 |
| Assess pleura only if lungs are abnormal | I1 (unconditional-edge rule) |
| Delete the verifier | I2 |
| Give the report writer the image | I3 |
| Final-check variant without the contradiction or negative-provenance check | I4 |
| Condition referencing a concept not in the vocabulary | B9 |

### 4.5 Canonical vocabulary and assertion states (new in v0.6) [DESIGN; decisions D2–D15]

**Source of truth:** `docs/vocab_v0.1.yaml` (draft; becomes `vocab-1.0.0` when frozen, §14 M3).

**Concept layer (D2).** Stable concept IDs, at or finer than CheXpert granularity, so that each maps **many-to-one** to at most one CheXpert label. The 14 CheXpert labels (S01 Table 1; S02 §3.1) are used only as an evaluation mapping target. Rationale [SRC]:
- they carry no side, severity or location (S02 §3.1);
- No Finding is derived from the other labels (S01 "Mention Aggregation");
- Pneumonia is a clinical diagnosis by the authors' own description (S01 "Data Collection and Label Selection");
- Support Devices is already one of the 14 (S02 §3.3), so v0.5's "14 + devices" double-counted.

**Concept status in the draft vocabulary:**

| Status | Concepts | Use |
|---|---|---|
| `active` | Cardiomegaly, Enlarged cardiomediastinum, Lung opacity (generic), Consolidation, Atelectasis, Edema, Lung lesion, Pneumothorax, Pleural effusion, Fracture, Support device (+ subtypes) | Asked by region templates; writable |
| `mapping_only` | Pleural Other | No VLM question; specific concepts map to it only after the labeler's scope is checked [UNKNOWN] |
| `excluded` | Pneumonia (D7) [CLIN] | Never asked, never written; excluded from gate; reported on TEST via GREEN |
| `derived` | No Finding (D5) | Not a concept, not a question; `study_normal` flag only |
| `candidate` | Extension concepts seen in source examples (low lung volumes, hyperinflation, emphysema, vascular congestion, scarring, mediastinal widening, hilar prominence, degenerative spine changes, osteopenia, surgical clips/wires) | Inactive until the D9 frequency audit + clinical approval |
| `other` | `OTHER` | Controlled free-text escape (below) |

**Assertion and status states (D2–D5).** Kept separate at each stage:

| State | Level | Created by | Written in report? | Expected evaluator view |
|---|---|---|---|---|
| `present_definite` | Entry | VLM affirmation (± verifier) | Yes, lexicon phrase | CheXbert positive |
| `present_probable` | Entry | VLM "probable" | Yes, hedged phrase | CheXbert positive or uncertain — **verify (D14)** |
| `indeterminate` | Entry | VLM "uncertain", unresolved conflict, split probe, quality flag | Yes, hedged phrase | CheXbert uncertain; RadGraph OBS-U (S03 §3) |
| `absent` | Entry | **Only** an explicit negative answer to a question actually asked | Only if the concept is on the pertinent-negative list (D3) [CLIN] | CheXbert negative; RadGraph OBS-DA |
| `not_queried` | Implicit | Concept not in the node's question set | **Never** | Blank |
| `not_assessed` | Region and concept | Parse failure or refusal after retry (§5.2) | Fixed limitation sentence (D4); never as normal or absent | Blank |
| `not_mentioned` | Report only | Any concept absent from the final text | — | CheXbert blank |

**Hard rules** (unit-tested at M3):
1. No code path converts `not_queried` or `not_assessed` into `absent`.
2. `OTHER` entries may not be `absent` (prevents unsupported free-text negatives).
3. The writer may state a negative only for an `absent` entry of a pertinent-negative concept.
4. **No Finding / `study_normal` (D5):** `true` only if no entry is `present_*` or `indeterminate` **and** no region is `not_assessed`; `undetermined` if any region is `not_assessed`. The writer never writes "no finding"; it writes the pertinent negatives.
5. **Bilateral merge** (RECORD): the same concept recorded `present_*` in both lung (or both pleural-side) nodes becomes one `bilateral` entry for writing; both source entries remain traceable.
6. **Owner region (D10):** each concept has one owner region (attribution, §7.2) and optional secondary regions where it may also be recorded.

**`OTHER` mechanism (D9).** ≤ 8 tokens, required region, optional side; assertion ∈ {present_definite, present_probable, indeterminate}; linted (no study-specific or prevalence content); no CheXpert mapping, so **invisible to the gate**. Its rate per arm is reported (§10.2). The vocabulary is frozen; evolution cannot add concepts.

**Lexicon (D14).** One canonical phrase pattern per assertion and one limitation sentence per region are fixed in the vocabulary file. At M3 every phrase is run through CheXbert and RadGraph and the resulting class / entity label is recorded (round-trip test). This is a deterministic software test of our own fixed phrases, not evaluator validation; the phrases are frozen before any arm result is seen and are **never tuned against evaluator scores**.

---

## 5. Information flow, uncertainty, failures, coverage, consistency

### 5.1 Information passed between steps [DESIGN]

| From → To | Passed | Withheld (why) |
|---|---|---|
| Executor → VLM (region) | Image, region question set (from vocabulary), output schema, quality flags | Other answers, classifier output (independence) |
| Executor → VLM (zoom) | Crop, one targeted question about one concept | Earlier answer (anchoring) |
| VLM → state | Parsed entries (concept IDs, assertion, attributes) tagged with source node and call id | Raw text kept in log only |
| State + graph → guidance LLM (D/F) | State summary (region status, entries by concept/assertion/side, open conflicts), last 3 steps, local 2-hop subgraph text | Image, reference, other studies |
| State + tool list → guidance LLM (B) | Same summary and last 3 steps; generic tool descriptions instead of a subgraph | Image, reference, other studies |
| Guidance LLM → controller | Advice text + suggested action | — |
| State → controller | State summary, admissible actions, budget, advice | **The graph**, image, reference |
| State → verifier | Entries and support records | Image |
| Evidence → writer | `present_*` and `indeterminate` entries; `absent` entries **only** for pertinent-negative concepts; `not_assessed` regions (for limitation sentences); quality flags; frozen lexicon | Image, raw VLM text, `not_queried` concepts |
| Report + evidence → final checker | Both | Reference |
| Logs → aggregator (evolution) | Category counts by owner region / node / edge (§7.2) | All text, study IDs |

**Arms A and B** do not use the vocabulary or lexicon; their text is free. All evaluators score text vs text for every arm (§10).

### 5.2 Failure handling (identical across arms where applicable)

| Failure | Handling | Logged as |
|---|---|---|
| Unparsable output | One stricter retry (counts as a call); then all concepts of that question set `not_assessed` and the region `not_assessed` | `parse_fail` |
| Concept outside the region's schema | Synonym lookup → concept ID; else `OTHER` if it passes the linter; else dropped and logged | `concept_unmapped` |
| Refusal / empty | Same as unparsable | `refused` |
| Inadmissible controller choice | Treated as `proceed` | `invalid_choice` |
| Guidance call fails, or advice asserts findings | Controller runs with empty advice | `guidance_fail` / `advice_discarded` |
| Budget at the reserve for invariant-guaranteed steps | Optional actions inadmissible | `budget_floor` |
| Budget exhausted before report | Code template report from evidence (same lexicon and negative rules) | `forced_template` |
| Executor error / timeout | Rerun once; then empty report | `system_fail` |

**Analysis rule:** every test study is analysed in every arm; failure rates are reported; a sensitivity analysis excludes studies failing in any arm.

### 5.3 Uncertainty [DESIGN]

- **`indeterminate` arises from:** the VLM answering "uncertain"; an unresolved disagreement between a zoom read or the classifier and the region read; split probe answers; a quality flag affecting the region.
- **`present_probable`** arises only from the VLM answering "probable"/"likely".
- **Expression:** the fixed lexicon in the vocabulary file. The writer may not invent hedges.
- **Evaluation caveat** [SRC + PROJ]: no validated hedging metric exists, and hedging conventions move label scores [PROJ: T7 A9 via fit assessment R11]. S01 shows the appropriate treatment of "uncertain" differs by finding (uncertain→positive best for Atelectasis and Edema, uncertain→negative best for Consolidation; S01 "Comparison of Uncertainty Approaches"). RadGraph's uncertain entity type has its lowest F1 (0.700 MIMIC; S03 Table 4). The gate's rule is therefore fixed with a sensitivity analysis (§7.5, §11.6).
- **Limit:** confident errors yield no uncertainty signal (C-P13-05).

### 5.4 Evidence verification rules and variants [DESIGN]

**Seed variant V1 ("independent support"):**
1. **Assertion conflict** (present vs absent): resolve only if an independent source (crop read or classifier above threshold) agrees with one side; otherwise `indeterminate`.
2. **Side conflict:** same rule; otherwise keep the entry with side `n/a` and flag (side is never guessed).
3. **Classifier–VLM disagreement without conflict:** flag only, unless a zoom read agrees with the classifier.

| Variant | Conflict rule | Expected effect [HYP] |
|---|---|---|
| V1 | Resolve only with independent agreement; else `indeterminate` | Conservative; may over-hedge true findings |
| V2 | Keep the original full-image read unless ≥ 2 independent sources disagree | Fewer hedges; possibly more confident errors |
| V3 | Resolve toward the crop read when a crop read exists; else V1 | Trusts zoom |

**Fixed in every variant:** the verifier **never adds entries** (C-P10-13 [PROJ]) and **never creates `absent`** (v0.6). Because the gate counts `indeterminate` as asserted (§7.5), switching to a more hedging variant cannot lower gate false findings by hedging alone.

[DECISION] The variant set is finalised at the seed-graph stage, before evolution starts.

### 5.5 Coverage and consistency (`FINAL_CHECK`) and variants [DESIGN]

**Seed variant F1:**

| Check | Method | On failure |
|---|---|---|
| Region coverage | Every region on the coverage list `assessed` or `not_assessed`; every `not_assessed` region has its limitation sentence | Add the missing limitation sentence (code) |
| Traceability | Each sentence maps to ≥ 1 entry or to a `not_assessed` region | One regeneration |
| Internal contradiction | Rules over extracted entities + LLM | One regeneration |
| **Negative provenance (v0.6)** | Every negative sentence maps to an `absent` entry of a pertinent-negative concept that was explicitly queried | Remove the sentence (code); log `unsupported_negative` |
| Laterality/certainty consistency | Text matches entries | One regeneration |
| Still failing | Code template from evidence | `forced_template` |

| Variant | Difference from F1 | Allowed by I4? |
|---|---|---|
| F2 | Flag only. No regeneration: failing sentences are removed, then the template fallback applies | Yes |
| F3 | F1 without the laterality/certainty check | Yes |
| F4 | F1 with up to two regenerations | Yes (call cap applies) |

Traceability, contradiction and negative-provenance checks are fixed in **every** variant; a variant lacking any of them is not in the whitelist (I4).

The **outcome** contradiction detector must differ from the in-pipeline one [DECISION]. It is unvalidated; contradiction rate is descriptive (§10.3).

---

## 6. Static-graph execution procedure (arm D; each evolved graph F_r at CONFIRM and TEST)

1. Freeze the graph; record SHA-256 and commit in the registry. Verify the graph's `vocabulary_version` hash.
2. Load pinned models and evaluators; verify the lockfile hash.
3. **Determinism check:** re-run 20 PILOT studies twice; outputs must be identical at temperature 0. If not, record the rate and switch the gate to re-evaluating the incumbent (§7.5).
4. Run `execute` on all studies of the split in a seeded order, checkpointing every 50.
5. Write per-call, per-study and report logs (JSONL; reports also CSV keyed by hashed ID).
6. Score only after the full run completes. TEST is scored once.
7. Compute realised calls, tokens and wall-clock per study.

---

## 7. Self-evolution mechanism (arms F₁, F₂, F₃)

### 7.1 Loop [DESIGN; adapted from PG Algorithm 1, §C7–C10]

```text
for run r in {1,2,3}:                          # different DEV/VAL draws; same TEST
  G* = seed; S*_val = score(G*, VAL_r)         # paired per-study vector, cached
  R = []                                       # rejection memory
  for round k in 1..K:                         # K fixed in advance (e.g., 4) [DECISION]
     T = execute_all(G*, DEV_r)                # reuse if G* unchanged since last round
     E = evaluate(T, gate_evaluator)
     Σ = aggregate(T, E)                       # §7.2
     Δ = refiner(G*, Σ, grammar, R)            # edit set, any size (§7.3)
     G' = apply(G*, Δ)                         # deletions before additions, as PG §C10.1
     if not validate(G') or not lint(G'):      # invariants I1–I4 + checks B1–B9 (§3.4)
          R.append((Δ, "invariant/structural/lint", diagnostics)); continue
     S'_val = score(G', VAL_r)
     decision, stats = gate(S'_val, S*_val, cost(G'), cost(G*))   # §7.5
     log_round(...)
     if decision == accept: G* = G'; S*_val = S'_val
     else: R.append((Δ, "gate", stats))
  F_r = G*
  record Δ_VAL(F_r − seed on VAL_r); Δ_CONF(F_r − seed on CONFIRM)   # §11.4
```

### 7.2 Trace collection and aggregation [DESIGN; revised v0.6]

Each gate-evaluator error on a DEV study is a disagreement on one CheXbert label (§7.5). It is mapped to concepts and nodes through the vocabulary's **inverse map** (label → concept IDs):
- **false finding** (generated asserted, reference not asserted): the `source_node`s of the entries whose concept maps to that label; if the asserting sentence came from `OTHER` or cannot be traced, counted as `untraced`;
- **missed finding** (reference asserted, generated not asserted): the **owner region(s)** of the concepts mapped to that label (D10). For labels mapped from concepts with different owners (e.g., Enlarged Cardiomediastinum from heart and airway/mediastinum concepts), the error is counted once under each owner region and flagged `multi_owner`.

The aggregator (code only) outputs Σ:

| Statistic | Granularity |
|---|---|
| Error counts and per-study rates | category × owner region × CheXbert label |
| Optional-check usage | per edge: admissible / chosen / triggered |
| Guidance usage (v0.4) | per decision node: guidance calls, suggested-action distribution, adherence rate, discarded-advice rate |
| Check help/harm | per optional node |
| Conflict and resolution counts | per verifier rule (and current verifier variant) |
| Region coverage at run time (`not_assessed` rate) | per region and concept |
| `OTHER` rate, unmapped-concept rate, unsupported-negative removals (v0.6) | per region |
| Regeneration outcomes | per final-check variant |
| Parse failures, forced templates, budget-floor hits | per node |
| Realised calls and tokens | per node |

**Withheld:** report and reference text, study IDs, image content, per-study examples, `OTHER` free text. Finding names appear only as concept IDs.

**Optional [DECISION]:** probe-based attribution (§10.5) on 100 sampled DEV errors per round.

### 7.3 Candidate edits: typed grammar, edit sets without a cap [DESIGN; v0.3]

**Edit set.** Each round the refiner returns one **edit set**: a list of any number of typed edits, applied together and judged together by the gate. There is **no cap** (PG §C8). **Approved decision:** if the M7 dry run shows broken large rewrites, a cap may be introduced **before pre-registration**, with the reason recorded (§15).

| Code | Edit | Constraint |
|---|---|---|
| E1 | Add/remove an optional node (`ZOOM`, `SECOND_READ`, `PROBE`) on an existing edge | Library types only; targeted concept must be active |
| E2 | Change an edge condition | Only to another pre-registered predicate. Not allowed on edges into `ASSESS_REGION` (I1) |
| E3 | Convert an optional check between advised and triggered | Call cap must hold |
| E4 | Reorder `ASSESS_REGION` nodes (any permutation) | I1 must hold |
| E5 | Add/remove/replace a guidance or pitfall line | Whitelist template (§7.4) |
| E6 | Change an optional-node parameter | Fixed set (crop name; probe k ∈ {3, 5}; target concept from the region's active concepts) |
| **E7** | Switch the verifier variant | V1–V3 (§5.4) |
| **E8** | Switch the final-check variant | F1–F4 (§5.5) |
| **E9** | Merge two or more `ASSESS_REGION` nodes into one | Merged `covers` must have a pre-written union-question-set template. Allowed merges fixed at the seed stage [DECISION], e.g., left + right lung; pleura + lungs |
| **E10** | Split an `ASSESS_REGION` node by side or zone | Side/zone crop template must exist (lungs, pleura) |
| **E11** | Remove `QUALITY_CHECK`, make it conditional, or restore it | Conditional only on pre-registered predicates |
| **E12** | Change an `ASSESS_REGION` node's input between full image and a fixed crop | Template variant must exist |

**Never editable:** prompt template text, models, decoding, the coverage list and region scopes, the report writer's input, the call cap, the predicate vocabulary, and **(v0.6) the canonical vocabulary, concept statuses, region question sets, pertinent-negative list, lexicon and limitation sentences, owner regions, and all evaluator mapping tables** (D15).

**Output format:** `{"edits": [{edit_code, target, payload}, …], "rationale": "…"}`. The rationale is logged but never used by the gate.

### 7.4 Structural validation and content linting

- **Invariant and structural validation:** §3.4.
- **Allowed edge-text templates**, for example:
  - "Re-examine {region} for {concept display name} using {tool}";
  - "Do not change {field} unless {independent source} agrees";
  - "If {state predicate}, prefer {action}".
- **Blocked:**
  - presence or prevalence assertions;
  - co-occurrence rules between findings (fit assessment R9);
  - numeric priors in text (cf. PG §C8);
  - 8-token n-gram overlap with DEV reports;
  - study-ID patterns;
  - **(v0.6)** finding terms that are not active concept display names or synonyms.
- **Audit:** you review the edge text of every accepted graph, and the review is recorded (control C8).

### 7.5 Strict acceptance gate [revised v0.6]

**Gate evaluator scoring (D5–D7).** CheXbert labels the generated Findings text and the reference Findings text (S02 §3.1: 13 labels ∈ {blank, positive, negative, uncertain}; No Finding ∈ {blank, positive}). Per study and per **gate label**:
- **Gate label set (12):** Enlarged Cardiomediastinum, Cardiomegaly, Lung Opacity, Lung Lesion, Edema, Consolidation, Atelectasis, Pneumothorax, Pleural Effusion, Pleural Other, Fracture, Support Devices. **Excluded:** No Finding (derived; double-counts; weakest head, F1 0.640, S02 Table 2) and Pneumonia (not assessed by design, D7).
- **Primary rule (D6):** a label is *asserted* if CheXbert outputs positive **or uncertain**; *not asserted* if negative or blank. False finding = generated asserted & reference not asserted; missed finding = the reverse. Treating uncertain as asserted prevents gate gains from hedging.
- **Sensitivity rule:** uncertain = not asserted (reported for CONFIRM/TEST; never used for gate decisions).
- **Family sensitivity (D8):** Lung Opacity, Consolidation, Atelectasis, Edema and Lung Lesion collapsed to one "parenchymal" label (reported on CONFIRM/TEST only).

The gate compares each candidate with the incumbent on VAL_r study by study: d_i = errors_i(candidate) − errors_i(incumbent), with errors = false + missed findings under the primary rule.

The gate judges the **whole edit set**. The edit set is accepted **only if all** of the following hold [DESIGN; approved stricter gate]:
1. **Improvement beyond noise:** the one-sided 95% paired-bootstrap upper bound of mean(d) is below −m. The margin m ≥ 0 is set in P2 so that the null-edit false-accept rate is ≤ 5% [DECISION: target rate].
2. **No important category worsens:** for each guard category, the 90% lower bound of the mean increase is ≤ 0, **and** the point increase is ≤ τ_c [DECISION]. Guard categories:
   - **false finding** (CheXbert, primary rule);
   - **missed finding** (CheXbert, primary rule);
   - **internal contradiction** (reference-free detector; unvalidated, §10.3);
   - **(v0.6) `not_assessed` rate** (process measure; guards against edits that buy accuracy by failing to assess regions).
   - **Location/laterality and severity cannot be guarded**, because CheXbert does not measure them (S02 §3.1). They are monitored on CONFIRM and TEST with GREEN's location and severity categories (§16).
3. **Cost (control for "cost drift"):** mean realised calls stay ≤ cap, and the parse-failure rise stays ≤ a pre-set amount.
4. **Ties are rejected.**

Criterion 2 guards against "hitchhiking" edits within the guard categories; residual risk outside them is examined by leave-one-out analysis (§11.6).

If the determinism check passes, cached incumbent outputs are reused. Otherwise the incumbent is re-run alongside each candidate.

### 7.6 Rejected edits, stopping, returned graph, confirmation

- **Rejection memory:** rejected edit sets and their reasons are given back to the refiner, as in PG §C10.3. An identical re-proposal of a whole set is rejected without validation; a new set containing some previously rejected edits is allowed.
- **Stopping:** fixed K rounds, with no early stopping (PG §C7).
- **Returned graph:** the incumbent after round K, never selected on TEST (PG §F7).
- **CONFIRM** [DECISION; recommended]: Δ_CONF is computed once per run as an overfitting diagnostic. It does **not** decide whether the graph goes to TEST.

---

## 8. Data

### 8.1 Primary dataset: IU X-Ray (Open-i) [PROJ]

- Public. Used in P02, P05, P08, P10, P11 and P12 [PROJ: literature matrix].
- Usable size under our filters is not stated in project documents. For orientation only: P10 reports 3,199 frontal studies (§4.1, p. 26369); P11 uses a 4,168-image subset ⚠.
- **Licence:** [UNKNOWN]. Confirm on the distribution page and record it.
- **Evaluator fit** [SRC]: none of S01–S03 or P04 validates on IU X-Ray; S01 only describes OpenI ("Existing Chest Radiograph Datasets").

### 8.2 Inclusion and exclusion [DESIGN]

| Rule | Reason |
|---|---|
| ≥ 1 frontal (PA/AP) image | Single-image task |
| Non-empty Findings after cleaning | Reference needed |
| Exclude Findings that are only de-identification tokens or < 3 words | No usable reference |
| One frontal image per study (first by file order) [DECISION] | Unit = study |
| Adults only | Project scope [PROJ]. [UNKNOWN] whether IU metadata allows age filtering; if not, state it |
| English | Project scope |

Report counts removed at each step.

### 8.3 Preprocessing [DESIGN]

- **Images:** convert to 8-bit PNG at the VLM's input size, preserving aspect ratio; no enhancement; compute crops at original resolution.
- **Text:** extract Findings and normalise whitespace; keep de-identification tokens as one placeholder; never rewrite references.
- **Strata (D11; v0.6):** run CheXbert once on references. **Abnormal** = any of the 12 pathology labels (the 13 non-No-Finding labels minus Support Devices; Pneumonia included here because only references are labelled) positive **or uncertain**; otherwise **normal**. No Finding is not used (S02 Table 2, §6).
- **Vocabulary frequency audit (D9; v0.6):** run RadGraph (or, if unavailable, CheXbert plus a term count) on **PILOT + POOL** references only — never CONFIRM or TEST — to rank candidate extension concepts by frequency. Clinical approval then decides activation.
- **Orientation:** manually check 50 random images.

### 8.4 Splits [DESIGN]

Split by patient if IU provides patient identifiers. Otherwise split by study and state the limitation [UNKNOWN; issue I7].

| Split | Size (provisional) | Use | Touched |
|---|---|---|---|
| PILOT | 150 | Pilots, prompt development, lexicon round-trip test, vocabulary audit | Repeatedly |
| TEST | Power-based (§11.5); planning value 350–500 | All arms | Once, after pre-registration |
| CONFIRM | 200 | Δ_CONF per run | Once per run |
| POOL | Remainder | DEV_r (≈ 600) and VAL_r (≈ 400), drawn disjointly per run with seed r; references also used once for the vocabulary frequency audit | Within run r |

- If POOL cannot supply 1,000 studies per run, VAL size takes priority [DECISION].
- Stratify all splits by normal/abnormal (§8.3).
- Hash the manifests before any experiment.

### 8.5 MIMIC-CXR (planned external test; not in the minimal design)

Official test split; frontal; Findings. Used **only after your own credentialed access is approved**, and with local models only (§13).

---

## 9. Experimental conditions

### 9.1 Core arms (RQ v0.4 §8.1)

| Arm | Description | Role |
|---|---|---|
| **A** Single pass | VLM writes findings from the full image in one call (free text) | Descriptive anchor |
| **B** No-graph agent | Same VLM, guidance LLM, controller, tools, shared templates and call cap. Procedure: VLM draft → loop of decision steps → revise. Generic advice from tool descriptions. No coverage invariants, evidence record, verifier **or canonical vocabulary** (free text) | RQ2 comparison; "extra advice call without a graph" control |
| **D** Frozen seed graph | §3–6, with the frozen vocabulary | RQ2 intervention; RQ1 comparison |
| **F₁, F₂, F₃** Evolved graphs | §7, same frozen vocabulary | RQ1 intervention |

Optional arms: Appendix A (hand-revised graph) and RQ v0.4 §8.3.

### 9.2 Held constant

VLM version and quantisation; text LLM; classifier and thresholds; crop geometry; shared prompt templates; decoding (temperature 0 except `PROBE`); call cap; evaluator versions; TEST studies; **the frozen vocabulary and lexicon across D and F₁₋₃**.

### 9.3 Budget matching (C1)

1. B's cap = D's mean realised calls on PILOT, **counting guidance calls**. Realised guidance calls per arm are reported separately.
2. Realised calls are reported per arm. If B and D differ by > 10% on TEST, run a matched-subset sensitivity analysis (studies within ± 1 call).
3. Evolved graphs are kept under the cap by gate criterion 3.

### 9.4 Prompt-effort parity (C3)

Prompt development for B and D uses PILOT only. Time per arm is logged; target ≤ 20% difference [DECISION]. Vocabulary and lexicon authoring time is logged separately and counted as D-side effort.

---

## 10. Evaluation measures

All evaluators score **generated Findings text vs reference Findings text**, for every arm. None reads the evidence record (v0.6).

### 10.1 Primary outcome

**Clinically significant errors per study** on TEST, compared as paired per-study differences, using **GREEN significant-error counts**. Fixed in advance on published evidence (§10.3). Test evaluator only, never used inside the gate.

| Strength | Limitation |
|---|---|
| Category counts suitable for paired tests; open model runs locally [PROJ: literature matrix P07] | Weakest on hallucination and omission (C-P07-09); validated on human-written reports, not VLM findings (T1 L2); no laterality category; LLM-judge dependence; teacher-prompt wording conflicts with categories (a)/(b) [PROJ: P07 analysis, A.1 p. 385]; normal statements counted as matched findings [PROJ: P07 analysis, A.2 p. 386], so the **count** (not the GREEN ratio) is used |

Comparison categories (e)/(f) are excluded, since IU has no prior studies [DECISION]. GREEN needs no vocabulary mapping.

### 10.2 Secondary measures

| Measure | Type | Use | Limitation |
|---|---|---|---|
| Errors by category (test evaluator) | Reference-based | H1 #4; H2 mechanisms | Weak per-category validity |
| CheXbert 12-label asserted-disagreement count (§7.5) | Reference-based | **Gate evaluator (fixed)**; robustness check on TEST (§11.1) | Coarse; no side/severity; alignment with radiologist error counts unpublished (§10.3) |
| RadGraph F1 (P04 definition: exact token + entity label; mean of entity F1 and relation F1, P04 p. 9) | Reference-based | **Secondary**; robustness check on TEST; comparability | Lexical; sensitive to phrasing (§16) |
| Internal contradiction rate | Reference-free | Safety secondary; gate guard | Detector not validated (§10.3) |
| Laterality-error indicator | Reference-based | H2 mechanism | Side extraction unvalidated; RadGraph encodes side only as a modifier token (S03 Fig. 2) |
| Region coverage; evidence traceability | Process | Procedure ran as intended | Not correctness |
| **`not_assessed` rate; limitation-sentence rate (v0.6)** | Process | Honesty of coverage; gate guard | — |
| **`OTHER` rate; unmapped-concept rate (v0.6)** | Process | How much output falls outside the vocabulary (and the gate's view) | Arms D/F only |
| **Unsupported-negative removals (v0.6)** | Process | Negative-provenance check activity | Arms D/F only |
| Check help/harm ratio | Process | Value of optional checks | Uses reference |
| Advice adherence (v0.4) | Process | Share of decisions following the suggested action | Not correctness |
| Advice help/harm (v0.4) | Process | Errors after followed vs not-followed advice | Observational |
| Validation-to-test transfer (§11.4) | Methodological | H1 #2 | Δ_VAL is selection-biased |
| Regression rate | Methodological | v0.2 §3.5 | Category validity |
| Evolution history | Descriptive | Accepted/rejected edit sets, sizes, invariant rejections, structural changes | — |
| Gate false-accept rate | Methodological | RQ1 testability | Pilot only |
| Calls, tokens, latency, GPU-s | Cost | Every contrast | — |
| Report length (C10) | Descriptive | Interprets negative-statement effects | — |
| Human-audited error rate (optional, §10.4) | Human | Corroboration | Small n |

BLEU/ROUGE/METEOR/BERTScore appear in the appendix only. RadCliQ (P04 p. 5, Table 4: τ = 0.615 on n = 40 held-out MIMIC impression points) is **not adopted**; it may be reported as an appendix item only.

### 10.3 Evaluator justification from published evidence (v0.5; corrected in v0.6)

**Researcher decision (2026-10-15):** evaluators are justified by published evidence; no evaluator-validation pilot. Perturbation testing is future work. The lexicon round-trip test (§4.5) is a software test of our own phrases, not evaluator validation.

| Role | Evaluator | Published evidence | Known limitation |
|---|---|---|---|
| **Primary test outcome** | GREEN, significant-error counts | Kendall τ = 0.63 (95% CI 0.56–0.69) with radiologist error counts on ReXVal; inter-expert τ = 0.81 (P07, Table 6) ⚠ not re-verified | Per-category accuracy weakest for false findings and omissions (0.34 / 0.38; P07, Table 4) ⚠; no laterality category |
| **Gate evaluator** | CheXbert labels; 12-label asserted-disagreement count (§7.5) | **Labeling accuracy only** [SRC]: weighted-F1 0.798 (95% CI 0.775–0.816) vs CheXpert labeler 0.743 and a radiologist benchmark 0.805 on 687 MIMIC-CXR test reports (S02 Table 1, p. 1504; §4.4, p. 1505). **No published radiologist-alignment figure exists for label-disagreement counts.** (v0.5's τ = 0.499 was for CheXbert *vector similarity*, a different metric: P04 pp. 3, 8.) Deterministic and fast, suiting repeated gate scoring | Blind to location, side, severity and unlisted findings (S02 §3.1); 512-token limit (S02 §6); trained mainly on Impression-derived labels (S02 §3.2); weakest classes Pleural Other 0.534, No Finding 0.640, Lung Lesion 0.664 (S02 Table 2) |
| **Secondary / robustness** | RadGraph F1 | τ = 0.515 (95% CI 0.449–0.578) total errors; 0.531 (0.465–0.584) significant errors, on 50 ReXVal studies (P04 p. 3) [SRC] | Exact-token matching; RadGraph extraction RE micro-F1 0.82 MIMIC / 0.73 CheXpert (S03 Table 5); uncertain entity weakest (S03 Table 4) |

Gate evaluator ≠ test evaluator (control C6).

**Gaps the published evidence does not cover** (§16):
1. All three were validated on human-written MIMIC reports (P04 used **Impression** sections only, p. 8; S02 test set is MIMIC-CXR), not on VLM-generated **Findings** on IU X-Ray (T1 L2).
2. Whether they detect the errors the graph targets (omissions, side errors) on our outputs is not established. **A null result could reflect evaluator insensitivity.**
3. The gate's error count itself has no published alignment with radiologist error counts.
4. No published validation of the contradiction detector.

⚠ GREEN τ values and table locations still to be checked against the P07 PDF. P04 values were checked against the primary PDF on 2026-10-16.

### 10.4 Human audit on TEST (optional)

If a radiologist becomes available: a stratified random subset (e.g., 50–100 studies × arms B, D and pooled F), graded blind to arm against the images. Corroboration only. Without it, claims refer to "automated clinical evaluators with published radiologist agreement (GREEN, RadGraph F1) and a validated report labeler (CheXbert)".

### 10.5 Probe-based error attribution [PROJ: versionA §2.4]

| Category | Rule |
|---|---|
| Procedural | Correct ≥ 4/5 |
| Perception | Wrong ≥ 4/5 |
| Uncertain | Split answers, or hedged reference |
| Indeterminate | No probe possible |

Probe questions use the targeted concept's ID and display name. Used in P1 and in error analysis; measures headroom, not causation.

---

## 11. Statistical analysis and error analysis

### 11.1 Pre-specified comparisons [PROJ: RQ v0.4 §7.4]

| Question | Contrast | α | Primary statistic |
|---|---|---|---|
| RQ2 | D − B | 0.05, two-sided | Mean paired difference in significant errors/study; 95% percentile bootstrap CI (10,000 resamples over studies) |
| RQ1 | F̄ − D, where F̄_i = mean over r of errors_i(F_r) | 0.05, two-sided | Same |

- Wilcoxon signed-rank as a robustness check.
- **Cross-evaluator robustness rule** [DECISION; recommended; sign convention v0.6]:
  - for each evaluator, "improvement" means fewer CheXbert asserted disagreements (primary rule) and **higher** RadGraph F1;
  - a significant primary result is **robust** only if both point in the same improvement direction as GREEN;
  - otherwise it is **evaluator-dependent**; no additional significance tests.
  - If RadGraph F1 is unavailable (§15), the rule uses CheXbert only, and this is stated.
- No hierarchical gating and no correction across the two questions (issue I6), stated in the pre-registration.
- Single-pass (A) results are descriptive.
- All secondary outcomes are exploratory, with CIs.

### 11.2 Per-run stability (issue I2)

- For each run r, compute mean(F_r − D) on TEST with its 95% CI.
- Run r counts as **improving** if the point estimate is < 0.
- The H1 stability criterion holds if ≥ 2 of 3 runs improve.

### 11.3 Trade-off test (issue I3)

- For each category c in {false finding, missed finding, location/laterality, severity} (GREEN (a)–(d)): paired bootstrap of the mean increase in c, two-sided p-values, Holm-adjusted across the four categories.
- A category with an adjusted significant **increase**, alongside a primary improvement, is reported as a trade-off, not support.

### 11.4 Validation-to-test transfer (issue I4)

| Quantity | Definition | Note |
|---|---|---|
| Δ_VAL | mean(F_r − seed) on VAL_r | Biased toward improvement by selection |
| Δ_CONF | Same on CONFIRM | Unbiased, small n |
| Δ_TEST | Same on TEST | Primary per-run estimate |
| Transfer ratio | Δ_TEST / Δ_VAL (when Δ_VAL < 0) | Report with bootstrap CI |

**H1 contradiction #2** is met if Δ_VAL < 0 for a run while the CI of Δ_TEST includes 0 or lies above it, in ≥ 2 of 3 runs [DESIGN; DECISION to approve].

### 11.5 Sample size

n ≈ ((z₁₋α/₂ + z₁₋β)·σ_d/δ)², σ_d from P0, δ fixed in advance [PROJ: RQ v0.4 §7.3]. Illustration: σ_d = 1.0 and δ = 0.15 give n ≈ 350. Use the larger σ_d of the two contrasts.

### 11.6 Error analysis (exploratory)

1. Category profile per arm; normal vs abnormal strata (C5); report length (C10).
2. Node-level and owner-region attribution for errors in D and F.
3. Optional-check help/harm per check type.
3a. **Guidance analysis (v0.4):** adherence per arm and decision node; errors after followed vs not-followed advice; graph-derived (D) vs generic (B) advice comparison, incl. 20 sampled advice texts per arm.
4. **Evolution history:** per accepted edit set: size, types, category deltas on VAL; cumulative structural diff seed → F_r; rejection counts by reason and edit type.
5. **Leave-one-out attribution (v0.3).** Per run, revert one accepted edit set at a time and score on VAL_r.
6. Probe attribution of a random sample of D's TEST errors, to interpret a null RQ1.
7. Leakage audit rate for accepted edges.
8. **Hollow-coverage check (v0.3):** missed-finding rates for merged regions, D vs F_r on TEST.
9. Ten randomly sampled studies where D and F differ, with traces.
10. **Vocabulary diagnostics (v0.6):**
   - CheXbert results under the sensitivity rule (uncertain = not asserted) and the parenchymal-family collapse (§7.5);
   - `OTHER`, unmapped-concept, `not_assessed` and limitation-sentence rates per arm/region;
   - TEST errors on Pneumonia (reference-only label) reported separately;
   - lexical-advantage check: GREEN vs RadGraph F1 agreement in D/F vs A/B (a larger RadGraph-only gain in D/F than GREEN supports is flagged as possible lexical advantage, §16).

---

## 12. Compute, software, logging and reproducibility

### 12.1 Models [DECISION; all local, none retrained]

| Role | Candidates | Check before choosing |
|---|---|---|
| VLM | Qwen2.5-VL-7B or MedGemma-4B (frozen VLMs on IU X-Ray in R⁴ [PROJ: versionA §1]); Qwen3-VL-8B (RadAgents) | Licence; memory at chosen quantisation; JSON adherence to the vocabulary-generated schema in P0; whether IU X-Ray / Open-i was in training data [UNKNOWN] (C9) |
| Guidance LLM / controller / writer / refiner | ~7–8B instruction-tuned LLM, or the VLM's language model in text mode | Same model for all text roles mirrors PG (§D3) |
| Classifier | TorchXRayVision model ⚠ | Licence; label → concept mapping table; IU overlap |
| Evaluators | GREEN (local) ⚠; CheXbert (implementation linked in P04 p. 8; **checkpoint source and licence [UNKNOWN]**); RadGraph (checkpoint on PhysioNet under the **Credentialed Health Data License 1.5.0**, S03 §4.4; P04 p. 9) | Confirm access and licence at M1; pin the RadGraph F1 implementation to the P04 definition |

### 12.2 Compute estimate (to be replaced by P0 measurements)

| Item | Study-runs | Note |
|---|---|---|
| Pilots P0–P3 | ≈ 1,500 | Includes probes |
| Lexicon round-trip test, vocabulary audit | Text-only evaluator runs | Negligible GPU |
| Evolution: 3 runs × K = 4 × (DEV 600 + VAL 400) | ≤ 12,000 | Lower when DEV traces are reused |
| CONFIRM: 3 runs × (F_r + seed) × 200 | ≈ 800 | Seed CONFIRM run is shared |
| Leave-one-out (exploratory) | ≈ 3 × (accepted sets) × 400 | Optional, run last |
| Template library authoring and testing | ≈ 20 PILOT studies per template variant | — |
| TEST: A, B, D, F₁, F₂, F₃ × n | 2,100 (n = 350) – 3,000 (n = 500) | — |
| Evaluator scoring | All of the above | GREEN ≈ 2.6 s/sample on its authors' hardware (P01 Table 3) ⚠ |

Revised assumption (v0.4): ~12–20 calls per study, so roughly **180–420 GPU-hours** for the full design and **35–80 GPU-hours** for fallback A-0. All figures to be replaced by P0 measurements.

### 12.3 Software and logging [DESIGN]

- **Stack:** Python 3.11; PyTorch; `transformers` (or `vllm`); `jsonschema`/`pydantic`; `networkx`; `pandas`, `numpy`, `scipy`, `statsmodels`; `pyyaml`; evaluator packages; Git for code, graph registry and vocabulary; JSONL logs.
- **Vocabulary tooling (v0.6):** a loader that validates `vocab_*.yaml` (unique IDs; every active concept has an owner region in the region list; every CheXpert mapping is one of the 14 labels; inverse map computable), generates per-region JSON schemas and question sets, and computes the vocabulary hash.
- **Per-call log:** run_id, arm, split, graph_id/hash, vocabulary hash, study_hash, node_id, step; template id/hash, input hash; model id/revision/quantisation, decoding params, seed; raw output, parsed output, status; tokens, latency, GPU-seconds.
- **Per-study log:** final state, path, report versions with sentence→entry links, final-check results, totals.
- **Per-round log** [PROJ: versionA §7.9]: round, run_id, parent graph, edit-set JSON, edit-set size, edit codes, refiner-input hash; invariant check results; structural and lint results; VAL mean diff and CI, per-category diffs and CIs, cost delta; decision, reason, wall-clock, GPU-seconds.
- **Per-decision log (v0.4):** decision node, admissible set, guidance input hash, advice text, suggested action, chosen action, adherence flag, discarded flag.

### 12.4 Reproducibility [DESIGN]

- Pin everything: lockfile and container; model revision hashes; split manifest hashes; graph registry; **vocabulary file hash**; fixed seeds for splits, ordering, bootstrap and probes.
- **Pre-registration** (dated Project document, after pilots, before TEST) fixes: outcome and evaluators; the two contrasts; δ, m, τ_c and K; the grammar and predicate set; **the frozen vocabulary, gate label set and uncertain rule**; n; exclusion, failure-handling, per-run-improvement, trade-off and transfer rules (§11.2–11.4).
- **Release:** code, graphs, prompts, vocabulary and logs, without images or report text where the licence forbids it [UNKNOWN: IU terms].

---

## 13. Ethics and data governance

1. **Purpose:** research-use decision support only; not a diagnostic device [PROJ]. Generated reports are labelled as machine-generated.
2. **IU X-Ray:** public and de-identified. Record the licence, make no re-identification attempts, keep de-identification placeholders.
3. **MIMIC-CXR and PhysioNet-hosted tools:** use only under **your own** approved credentialed access and DUA; your supervisor's access does not extend to you. This applies to the RadGraph checkpoint as well (S03 §4.4). Send no credentialed data to hosted APIs. Read PhysioNet's current LLM-use guidance ⚠ [PROJ: versionA §3D] and record it.
4. **Storage:** access-controlled; no personal cloud sync. Logs containing report text are dataset-derived.
5. **Annotation:** [UNKNOWN] whether your institution requires ethics review for annotating public de-identified data. Ask your supervisor before any audit.
6. **Claims:** limited to RQ v0.4 §9, plus the vocabulary scope condition (§16).
7. **Bias:** single institution, English, adults. Normal/abnormal strata reported; no demographic subgroup claims [UNKNOWN: IU metadata].

---

## 14. Implementation milestones and acceptance criteria

Durations are not estimated; the timeline is unknown.

| # | Milestone | Acceptance criteria | Demonstrable to supervisor |
|---|---|---|---|
| M0 | Environment, data, splits | Lockfile builds; inclusion flow table; manifests hashed; orientation check; licence recorded; patient-ID question answered | Split report |
| M1 | Evaluators running **and access confirmed** | GREEN, CheXbert and RadGraph run on 20 reports; per-study outputs; **RadGraph and CheXbert checkpoint licences recorded; credentialed access obtained or §15 fallback invoked** | Smoke test + licence note |
| M2 | Arm A + **P0** (50 PILOT studies) | Parse failures after one retry < 5% [DECISION]; seconds/study and σ_d measured; determinism check done | Cost table |
| **M2b (v0.6)** | Vocabulary v1.0 | Frequency audit on PILOT + POOL references done; [CLIN] items signed off or explicitly recorded as researcher-defined; loader validation passes; **lexicon round-trip table** recorded for every phrase; vocabulary frozen and hashed | Vocabulary + round-trip table |
| M3 | Executor + seed graph v1 (static) + template and variant library | Invariant validator rejects one hand-made violating graph per invariant (I1–I4) and per B9; seed accepted; crop side mapping unit-tested; **negative-provenance and no-conversion-to-absent unit tests pass**; every template and variant runs on 20 PILOT studies with parse failures < 5%; guidance prompt yields a parsable suggested-action line in ≥ 95% of calls and finding-assertion advice in < 5%; 50 PILOT studies end-to-end; 100% of regions `assessed` or `not_assessed` (each `not_assessed` with its limitation sentence); every sentence traced | **Seed-graph milestone:** graph visualisation + example traces |
| M4 | Arm B, matched cap, generic advice | Shared templates incl. guidance template; realised calls within 10% of D on PILOT | Side-by-side traces |
| M5 | **P1 headroom** | Procedure-attributable share with Wilson 95% CI | Go/no-go memo for RQ1 |
| M6 | **P2 gate noise** | False-accept vs margin curve at planned VAL size under the §7.5 scoring; m chosen | Go/no-go memo for evolution |
| M7 | Evolution loop | Refiner yields schema- and invariant-valid edit sets in ≥ 50% of dry-run rounds [DECISION]; edit-set size distribution logged; linter blocks 100% of a planted leakage set (incl. non-vocabulary finding terms); one logged dry round | Evolution trace viewer |
| M8 | Pre-registration frozen | Dated Project document incl. vocabulary hash | Document |
| M9 | Main runs | A, B, D and F₁₋₃ on TEST; failure rates reported; no reruns after scoring | Run log |
| M10 | Analysis | All §11 outputs incl. robustness rule and vocabulary diagnostics; optional human audit | Results tables |
| M11 (optional) | Reviewer interface | Image, trace, evidence, report, disclaimer; read-only | Demo |
| M12 (optional) | Hand-revised graph (Appendix A) | Before M8 if adopted | — |

---

## 15. Failure modes and fallback scope

| Failure mode | Detected at | Fallback | What can still be claimed |
|---|---|---|---|
| VLM cannot follow structured outputs | P0 | Constrained decoding; switch VLM | — |
| Procedure-attributable errors below threshold [PROJ] | P1 | **A-0:** drop RQ1; run A, B, D and headroom analysis | RQ2; headroom evidence |
| Gate cannot separate edits from noise at affordable VAL size | P2 | RQ1 reported as **not testable**; keep A-0 | Gate-reliability analysis |
| **RadGraph checkpoint not accessible (v0.6)** | M1 | Drop RadGraph F1; robustness rule uses CheXbert only; vocabulary audit uses term counts; stated | All primary claims unchanged (GREEN) |
| **CheXbert checkpoint not accessible (v0.6)** | M1 | Gate cannot run as specified → researcher decision before pre-registration (candidates: CheXpert rule labeler on the same 12 labels, or RadGraph F1 as gate with a different secondary) | — |
| **No clinical sign-off for [CLIN] items (v0.6)** | M2b | Use the draft values, labelled "researcher-defined, not clinically validated", as a stated limitation | Same claims, with limitation |
| **`OTHER` rate high in D/F (v0.6)** | M3 / PILOT | Before freezing only: activate candidate concepts that explain most `OTHER` use; after freezing: report | Scope condition stated |
| Null result possibly due to evaluator insensitivity | M10 | Stated limitation; check CheXbert and RadGraph agreement; perturbation tests as future work | "No detectable difference by these evaluators" |
| No radiologist for the optional audit | Any | Omit §10.4 | Claims refer to automated evaluators only |
| Compute insufficient | P0 | Raise δ (state it); K = 3; reuse DEV traces; keep 3 runs | Larger detectable effect only |
| Refiner yields mostly invalid or trivial edit sets | M7 | Remove the most error-prone edit types (likely E9/E10); template-filled proposals | Evolution over a narrower space |
| Refiner produces large broken rewrites | M7 | Cap edit-set size before pre-registration; record the reason | Capped evolution |
| Guidance LLM produces mostly vague or finding-asserting advice | M3 | Revise the guidance template on PILOT; reverting to the merged controller needs researcher approval | Stated departure |
| Compute exceeds budget after guidance calls | P0 | Reduce K or TEST n first; removing guidance calls needs researcher approval | — |
| Merged/split templates fail in PILOT tests | M3 | Drop E9 and/or E10 | Evolution without restructuring regions |
| Leakage in an accepted edge | Audit | Retract, re-run from previous graph, tighten linter, report | — |
| B and D calls cannot be matched | M4/M9 | Cost–error curve; matched-subset sensitivity | Effect at stated cost difference |
| MIMIC access not approved | Any | IU X-Ray only | No external-validation claim |

**Minimum defensible study** [PROJ: versionA §9.2]: A-0. That is A, B and D on IU X-Ray with one VLM, plus headroom analysis.

---

## 16. Threats to validity not covered by controls

| Threat | Effect | Mitigation / reporting |
|---|---|---|
| **Information and selection asymmetry** (issue I5) | F uses DEV failure statistics and VAL selection; D uses neither | Claims limited per RQ v0.4 §9; Appendix A available; Δ_CONF and Δ_TEST |
| Gate evaluator blind to laterality and severity | Evolution could reduce label errors while side or severity errors grow | Monitored with GREEN (c)/(d) on CONFIRM and TEST; trade-off test (§11.3) |
| **Gate count has no published radiologist alignment (v0.6)** | The gate optimises label agreement, not a validated error measure | Stated (§10.3); TEST uses GREEN; Δ_CONF and Δ_TEST expose gains that do not transfer to GREEN |
| **Evaluators not validated on our outputs** | Published agreement from human-written MIMIC reports (Impressions in P04); a null result may reflect insensitivity | Published justification stated; robustness rule; future work |
| **Lexical advantage of canonical phrasing (v0.6)** [HYP] | D/F write from a fixed lexicon; if its wording matches labeler rules or reference tokens better than free text in A/B, D/F gain on CheXbert or RadGraph F1 without clinical gain (labeler wording sensitivity: S02 Tables 3, B6; RadGraph F1 exact-token matching: P04 p. 9) | Lexicon frozen on PILOT before any arm result; never tuned to evaluator scores; primary outcome is GREEN; lexical-advantage check (§11.6 item 10) |
| **Vocabulary narrows reporting (v0.6)** | Findings outside the vocabulary are flattened into `OTHER` or lost | Data-driven extension (D9); `OTHER` rate reported; **scope condition**: results apply to a vocabulary-constrained procedure |
| **Unsupported negatives (v0.6)** | Checklists invite stating findings as absent without assessment | No-conversion rule, pertinent-negative list, negative-provenance check in every final-check variant, unit tests |
| **Misleading mappings (v0.6)** | Enlarged Cardiomediastinum spans several concepts (S02 Table B6); Pleural Other undefined in S01/S02; whether CheXbert co-labels Lung Opacity with its children is unknown | Many-to-one mapping only; `mapping_only` / `candidate` statuses; family-collapse sensitivity |
| **Coverage invariant is region-level only (v0.6)** | I1 guarantees each region is examined, not that every finding is asked | Stated in the proposal; region scopes extended in writing (§3.2) |
| Text-only writer loses information the VLM saw | Shorter reports in D/F | Report length and omission category (C10) |
| Strength of arm B determines RQ2 | A weak B inflates H2 | Same tools, cap and templates; logged prompt-effort parity |
| **Generative guidance can hurt** (v0.4) | PG's full-graph guidance scored below no graph on ALFWorld (54.48 vs 72.58, PG Table 3) | Localised guidance; finding-assertion filter; adherence analysis |
| **RQ2 bundles several components** | D differs from B in graph-derived advice, coverage invariants, evidence record, verifier **and (v0.6) the canonical vocabulary and lexicon** | RQ2 tests the frozen procedure as a whole; stated in claim boundaries |
| IU X-Ray in pretraining | Inflated absolute scores | Check model cards; state |
| Topology vs edge text not separated | No claim that *graph structure* matters | Claim "procedure evolution" [PROJ: RQ v0.4 §9] |
| **Hollow coverage** (v0.3) | Merged nodes give each region less attention | Union question sets; missed-finding guard; §11.6 item 8 |
| **Weaker safety promise** (v0.3) | Quality check removable; verifier/final-check behaviour changeable | Stated; gate category guards; seed used in RQ2 unchanged |
| Departures from PG (§1.2–1.3) | Results do not test PG's published loop unchanged | Stated; RQ1 worded "PG-style … adapted" |

**Effect on the research questions (v0.6):** none on RQ1 or RQ2 wording or outcomes. The vocabulary is shared by D and F, so RQ1 compares graphs under identical vocabulary. For RQ2 it is one more bundled component of the procedure (row above). The proposal's claim boundaries should add: "results concern a procedure that reports through a fixed, pre-registered finding vocabulary".

---

## 17. Evidence that would falsify the main hypotheses

### 17.1 H1 (self-evolution) — counts against [PROJ: RQ v0.4 §3.7, operationalised]

1. The 95% CI of F̄ − D includes 0 or lies above 0 (§11.1).
2. Validation gain without test gain in ≥ 2 of 3 runs (§11.4).
3. Fewer than 2 of 3 runs have a negative point estimate on TEST (§11.2).
4. A Holm-significant increase in another category accompanies the primary improvement (§11.3).

**Not testable** (distinct from falsified): P2 shows the gate cannot separate edits from noise, or P1 shows headroom below threshold.

**Supported but narrowly:** H1 holds while realised calls in F exceed D materially ("improvement at higher cost").

### 17.2 H2 (graph guidance) — counts against [PROJ: RQ v0.4 §4.7]

1. The 95% CI of D − B includes 0 or lies above 0.
2. Fewer missed findings are offset by a Holm-significant increase in false findings (§11.3).
3. The difference disappears in the matched-realised-calls subset.

### 17.3 Interpretation matrix

| RQ2 | RQ1 | Interpretation |
|---|---|---|
| D < B | F̄ < D | Graph guidance helps, and self-evolution improves the graph |
| D < B | F̄ ≈ D | Guidance helps; evolution adds nothing detectable |
| D ≈ B | F̄ < D | Evolution improved a seed that initially did not beat B; compare F̄ with B (exploratory) |
| D ≈ B | F̄ ≈ D | No evidence that PG-style guidance or its evolution helps under these conditions |

No row supports "automatic evolution beats a human revising the graph with the same information" (RQ v0.4 §9).

---

## 18. Proposed system diagram

```mermaid
flowchart TB
  VOC[(Frozen canonical vocabulary\nconcepts, question sets, lexicon,\nevaluator mappings)]
  subgraph Inference["Per-study execution (arms D and F)"]
    IMG[(Frontal CXR)] --> QC[QUALITY_CHECK\nVLM]
    QC --> R1[ASSESS_REGION 1..R\nVLM, vocabulary-constrained JSON]
    R1 --> REC[RECORD\nevidence record: concept IDs + assertion states]
    REC -->|condition true| TRG[Triggered checks\nZOOM / SECOND_READ / PROBE]
    REC --> GUI[Guidance LLM\nreads 2-hop subgraph\n+ last 3 steps -> advice]
    GUI --> DEC{DECIDE\ncontroller reads advice,\nchooses admissible action}
    DEC -->|admissible optional action| OPT[ZOOM crop / SECOND_READ classifier / PROBE]
    OPT --> REC
    TRG --> REC
    DEC -->|proceed / next region| R1
    DEC -->|all regions done| VER[VERIFY_EVIDENCE\nrules + LLM; no additions, no new absents]
    VER --> GEN[GENERATE_REPORT\nfrozen lexicon, pertinent negatives,\nlimitation sentences]
    GEN --> FC[FINAL_CHECK\ncoverage / traceability / contradiction /\nnegative provenance / laterality]
    FC -->|fail, once| GEN
    FC --> OUT[Findings report + trace]
  end
  VOC -.-> R1
  VOC -.-> GEN

  subgraph Evolution["Offline evolution (F1-F3), DEV/VAL only"]
    OUT -.DEV report text.-> EV1[CheXbert gate evaluator\n12 labels, uncertain = asserted]
    EV1 --> AGG[Aggregator\ninverse map -> owner regions\ntext-free statistics]
    AGG --> REF[Refiner LLM\nedit set, any size,\ntyped grammar]
    RM[(Rejection memory)] --> REF
    REF --> VAL[Invariant validator I1-I4\n+ checks B1-B9 + linter]
    VAL -->|fail| RM
    VAL -->|pass| GATE{Strict gate on VAL\npaired bootstrap, margin m,\nguard categories, cost cap}
    GATE -->|reject| RM
    GATE -->|accept| REG[(Graph registry\nnew incumbent)]
  end

  REG -. frozen graph .-> Inference
  REG -. once per run .-> CONF[CONFIRM diagnostic\nΔ_CONF]
  OUT -. TEST text, once .-> EV2[GREEN test evaluator\n+ CheXbert/RadGraph robustness] --> STATS[Paired analysis\nD−B, F̄−D\n+ optional human audit]
```

---

## 19. Comparison of experimental conditions

| | A Single pass | B No-graph agent | D Seed graph | F₁₋₃ Evolved |
|---|---|---|---|---|
| Question served | Anchor | RQ2 comparison | RQ2 intervention; RQ1 comparison | RQ1 intervention |
| VLM / LLM / tools | VLM only | Same all | Same all | Same all |
| Coverage / verification / evidence-only / final-check invariants | No | No | Yes (seed backbone) | Yes (structure may differ) |
| Evidence record; report from evidence | No | No | Yes | Yes |
| **Canonical vocabulary and lexicon (v0.6)** | No (free text) | No (free text) | Yes (frozen) | Yes (same frozen file) |
| Verifier and final check | No | Generic self-critique | Yes | Yes |
| Guidance LLM advice | No | Generic (tool descriptions) | From 2-hop subgraph | From evolved subgraph |
| Optional checks | No | Free choice after generic advice | Graph-admissible, after graph advice | Same, evolved graph |
| Call cap | 1 | = D mean realised (pilot) | Cap | Cap (gate-enforced) |
| Uses DEV failure statistics | No | No | No | Yes, each round |
| Uses VAL for selection | No | No | No | Yes |
| Runs | 1 | 1 | 1 | 3 evolution runs |
| Status | Included (cheap) | **Essential** | **Essential** | **Essential** (dropped in A-0) |

---

## 20. Unresolved design decisions

| # | Decision | Recommendation / status | Blocks |
|---|---|---|---|
| 1 | **Decided (2026-10-16):** RQ1 wording "PG-style … adapted" | — | — |
| 2 | Supervisor confirmation of RQ1 primary / RQ2 secondary [RQ v0.4 §10.1] | — | Pre-registration |
| 3 | Add the hand-revised graph back as optional | Add if time allows (Appendix A) | M12 |
| 4 | VLM choice | Decide after P0 | M2 |
| 5 | Text LLM for controller/writer/refiner | Same model for all text roles unless refiner quality is poor in M7 | M3, M7 |
| 6 | **Decided (v0.5):** GREEN = test; CheXbert = gate; RadGraph = secondary | Justification corrected in v0.6 (#28) | — |
| 7 | Decision points per region vs one global | Per region, skipped when only `proceed` is admissible | M3 |
| 8 | Text-only report writer | Yes (traceability) | M3 |
| 9 | **Decided (v0.6):** closed finding vocabulary = own concept IDs mapped many-to-one to CheXpert labels (`vocab_v0.1.yaml`) | Replaces "CheXbert-14 + devices + other" | — |
| 10 | Predicate set for conditions | Draft at seed-graph stage; freeze at pre-registration | M7 |
| 11 | K, VAL size, margin m, tolerances τ_c (incl. `not_assessed` guard), false-accept target | K = 4; VAL ≥ 400; m from P2 at ≤ 5% | M6 |
| 12 | Probe attribution inside evolution rounds | Only if P0 cost allows | M7 |
| 13 | CONFIRM role | Diagnostic only | M8 |
| 14 | Per-run improvement, trade-off and transfer rules (§11.2–11.4) | As specified | M8 |
| 15 | Headroom threshold for A-0 | Set after P0 | M5 |
| 16 | Patient-level splitting in IU X-Ray | Check at M0 | M0 |
| 17 | Radiologist availability; ethics review | Ask supervisor | M10 |
| 18 | GPU access and timeline | Required for all estimates | All |
| 19 | **Decided (v0.3):** no cap on edits per round | — | — |
| 20 | **Decided (v0.3):** invariant-based protection, option B | — | — |
| 21 | Which region merges are allowed (E9) | Left + right lung; pleura + lungs; finalise at seed stage | M3 |
| 22 | Verifier variants V1–V3 and final-check variants F1–F4 | As in §5.4–5.5 | M3 |
| 23 | Run leave-one-out attribution | Yes if compute allows | M10 |
| 24 | **Done (v0.4):** RQ document invariant wording | — | — |
| 25 | **Decided (v0.4):** separate guidance LLM; matched generic advice in B | — | — |
| 26 | Guidance prompt wording and advice length cap | Adapt PG App. B.5; ~120 tokens | M3 |
| 27 | Generic tool descriptions for arm B's advice | Written before any results | M4 |
| 28 | **Decided (v0.6, D1):** gate stays CheXbert labels; justified by labeling accuracy; alignment gap stated | — | — |
| 29 | **Decided (v0.6, D2–D5):** assertion states; no conversion to `absent`; No Finding derived and excluded from gate | — | — |
| 30 | **Decided (v0.6, D6):** uncertain = asserted (primary); opposite rule as sensitivity | — | — |
| 31 | **Decided (v0.6, D8, D10, D11, D12, D14, D15, D16)** | As specified in §4.5, §7, §8.3, §11 | — |
| 32 | **[CLIN] (D3)** pertinent-negative list | Draft in `vocab_v0.1.yaml` (pneumothorax, pleural effusion, consolidation, cardiomegaly) | M2b |
| 33 | **[CLIN] (D7)** Pneumonia excluded from assessment and gate | Adopted; clinical confirmation pending | M2b |
| 34 | **[CLIN] (D13)** per-concept severity scales | None active; draft placeholders only | M2b |
| 35 | **[CLIN] (D17)** region scope extensions (hila, diaphragm/costophrenic, upper abdomen) | Adopted; clinical confirmation pending | M2b |
| 36 | **[CLIN] (D9)** activation of candidate extension concepts | After frequency audit | M2b |
| 37 | Owner regions for multi-region concepts (e.g., pneumothorax: pleura; ECM: heart) | Draft in vocabulary; clinical confirmation | M2b |
| 38 | Support-device subtype list and whether surgical clips/sternal wires count as Support Devices | Pending labeler check + clinical input | M2b |
| 39 | Classifier label → concept mapping table | Write at M3 | M3 |

---

## 21. Minimum viable experimental plan

**Goal:** answer RQ2 and decide, on evidence, whether RQ1 is testable, at minimum cost.

1. **Data:** IU X-Ray frontal + Findings. PILOT 150; TEST sized from P0 (planning 350–500).
2. **Models:** one VLM, one text LLM, one classifier; GREEN + CheXbert (+ RadGraph if accessible).
3. **Vocabulary:** freeze vocabulary v1.0 (M2b) before building D.
4. **Build:** arm A; executor + seed graph (D) with the guidance LLM; no-graph agent (B) with the generic advice call and matched cap.
5. **Pilots:** P0 (50 studies; cost, parse failures, σ_d, determinism); P1 headroom (100 studies, k = 5 probes); P2 gate noise (null edits on repeated VAL draws).
6. **Decision gate:** headroom ≥ threshold and margin feasible → evolution (M7), 3 runs, then A, B, D and F₁₋₃ on TEST. Otherwise (A-0): pre-register and run A, B and D on TEST.
7. **Analysis:** D − B (and F̄ − D if run) with bootstrap CIs; per-run stability; trade-off tests; transfer; category profile; coverage, contradiction and cost; robustness rule; vocabulary diagnostics; optional human audit subset.

**Cost:** A-0 about 35–80 GPU-hours; full design about 180–420 GPU-hours (§12.2).

---

## Appendix A — Optional hand-revised graph

**Status:** optional (RQ v0.4 §8.3; decision #3).

- **Question answered:** does automatic evolution beat one informed manual revision with the same information?
- **Input:** the Σ produced by the seed on DEV₁ in round 1.
- **Constraints:** same edit grammar, invariants and frozen vocabulary; up to K edit sets; fixed logged time budget (e.g., 3–4 hours); completed before any VAL, CONFIRM or TEST result is seen; all edits and reasons logged.
- **Execution:** static (§6); TEST once; optionally CONFIRM.
- **Contrast:** F̄ − M, exploratory unless pre-registered; if pre-registered, tested only if F̄ − D is significant.
- **Claim enabled:** "automatic evolution adds (or does not add) value beyond one informed manual revision by one researcher under a stated budget".

---

## Prioritised unresolved questions

1. GPU type, memory and hours, and the timeline.
2. **Access and licences for the RadGraph (credentialed PhysioNet) and CheXbert checkpoints.**
3. **Clinical sign-off for #32–#38** (pertinent negatives, Pneumonia, severity, region scope, extension concepts, owner regions, devices).
4. Supervisor confirmation of the question order (RQ1 primary, RQ2 secondary); radiologist availability; ethics review.
5. IU X-Ray patient-level splitting, age filtering, licence.
6. Which VLM follows the vocabulary-generated JSON schema reliably; IU X-Ray in its training data.
7. How CheXbert labels our lexicon phrases and child concepts (round-trip test, M2b); CheXbert behaviour on Findings text.
8. Procedure-attributable error share (P1) and gate false-accept rate (P2).

## Next action

**Confirm checkpoint access (RadGraph on PhysioNet; CheXbert source and licence) and send decisions #32–#38 to your supervisor or a radiologist.** In parallel, start M0–M2 (splits, evaluators, P0 with arm A); vocabulary freeze (M2b) follows P0 and the clinical answers.

---

### Change log
- **v0.1 (2026-10-13):** first specification, aligned with RQ v0.1 (five core systems; hierarchical testing).
- **v0.2 (2026-10-14):** core design A, B, D, F₁₋₃; hand-revised graph to Appendix A; two independent contrasts; PG Mode 1 vs Mode 3 fidelity; information-asymmetry threat; per-run stability, trade-off and transfer criteria.
- **v0.3 (2026-10-14):** no cap on edits per round; invariant-based protection (I1–I4); edit types E7–E12; fixed template and variant library; leave-one-out attribution exploratory; hollow-coverage and weaker-safety-promise threats.
- **v0.4 (2026-10-15):** PG's separate guidance LLM adopted; matched generic advice in arm B; advice adherence and help/harm measures; compute raised.
- **v0.5 (2026-10-15):** evaluators justified by published evidence only; roles fixed (GREEN test, CheXbert gate, RadGraph secondary); robustness rule; gate guards narrowed; human TEST audit optional.
- **v0.5 amendment (2026-10-16):** RQ1 worded "PG-style validation-gated self-evolution, adapted from Procedural Graphs".
- **v0.6 (2026-10-16):** researcher adoption of D1–D17 (`docs/vocab_eval_audit_v0.1.md`).
  - Gate τ misattribution corrected; CheXbert gate justified by labeling accuracy (S02).
  - Canonical vocabulary (`docs/vocab_v0.1.yaml`), assertion states, no-conversion-to-absent rule, derived No Finding, `OTHER` mechanism, bilateral merge, owner regions.
  - Writer rules (pertinent negatives, limitation sentences); negative-provenance check fixed in every final-check variant (I4).
  - Gate: 12 labels, uncertain = asserted, sensitivity and family-collapse analyses, `not_assessed` guard.
  - Region scope extensions [CLIN]; strata without No Finding; vocabulary frequency audit on PILOT + POOL only.
  - Vocabulary and mappings added to the never-editable list; check B9; milestone M2b; access risks; new threats and claim-scope condition.
