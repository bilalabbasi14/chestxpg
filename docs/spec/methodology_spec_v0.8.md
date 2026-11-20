# Technical Methodology and Experimental Protocol — Specification v0.8

**Project:** Adapting Procedural Graphs (PG) to chest X-ray (CXR) findings generation with a fixed VLM ("Version A", hybrid design, strict acceptance gate)
**Date:** 2026-11-20
**Status:** **Approved by the researchers, 2026-11-20.** Consolidates v0.7 (2026-10-21), its amendments v0.7.1 (2026-10-28), v0.7.2 (2026-10-28) and v0.7.3 (2026-11-13), the v0.8 collection list of decisions (from 2026-11-13), and the researcher decisions recorded in decision records 0010–0020 up to 2026-11-20. Once approved, it replaces all of them; v0.6 stays in this folder as the frozen baseline cited by decision records 0001–0013. Aligned with research questions and hypotheses v0.5 (one wording consequence for RQ v0.6 is listed in §16).
**Implementation state described:** repository `main` at `c91b46b` (2026-11-20). [CODE] facts come from the decision records and their amendments; they have not been re-checked by a consistency check since `d1b0616` (Appendix C).
**Items marked [DECISION] need researcher approval** (or the supervisor's) before pre-registration. **[CLIN]** items are researcher-approved and still need clinical sign-off.

---

## How to read v0.8

- **One document.** v0.8 states the current design. It does not repeat the history of how each rule was reached. Each rule carries the ID of the decision that set it (labels in §0.2); Appendix D lists every decision ID with its date, and the change log at the end summarises each version.
- **Section numbers are those of v0.6 and v0.7,** so decision records that cite "§5.5" still point to the right place. §6 gains §6.1 (run order); v0.7's §6 steps are §6.2 with the same step numbers. New open decisions continue §20's numbering (#46–#53); new code changes continue Appendix B.2's (B2.37–B2.45).
- **What changed since v0.7 in substance:**
  1. **Dataset:** MIMIC-CXR replaces IU X-Ray (D-1); public non-MIMIC images are for setup only (D-2) (§8, §13).
  2. **Edit space:** free PG-style structural evolution over a fixed executable library (V72-1 to V72-5); invariant I1b and the side-handling fix (V72-4) (§3.4, §7.3).
  3. **Reports and final check:** GENERATE_REPORT and FINAL_CHECK make no model call (W-1, W-2); one final-check variant, F1 (§3.2, §5.5).
  4. **Run order:** pre-registration of both RQs before any TEST run; TEST for A, B, D before evolution (R-1) (§6.1).
  5. **Models:** VLM MedGemma-4B for PILOT; second-read classifier fixed; SECOND_READ target concepts (S-1) (§2, §3.2, §12.1).
  6. **Pilot-driven changes:** quality flags need a reason and can run advisory; severity is not asked; invalid zone or side is coerced to `n/a` rather than dropping the finding; device and unsided-entry rendering (W-3) (§3.2, §4.5, §5.2).
  7. **Compute:** the v0.7 estimate is replaced by smoke-test measurements and four compute-cut options (§12.2).

---

## 0. Basis, scope and labels

### 0.1 Documents this specification is built on

| Document | Used for |
|---|---|
| Specification v0.7 and amendments v0.7.1, v0.7.2, v0.7.3 | The design being consolidated; later documents win where they conflict |
| v0.8 collection list (from 2026-11-13) | Decisions R-1, R-1a–c, D-1, D-2, W-1, T, E, S-1, W-2, W-3, V and the clean-up items |
| Decision records 0001–0020, with amendments to 2026-11-20 | How the code settles points the spec leaves open; researcher decisions recorded there |
| Research questions and hypotheses v0.5 | RQ1, RQ2, H1, H2, controls, claim boundaries |
| Prompt template design v0.2 | Template rules G1–G9 and decisions T1–T6 |
| Compute reduction options v0.1 | The four compute cuts (§12.2) |
| Consistency check of v0.7 (at `d1b0616`) | Results behind CC-1 to CC-6 and V72-4 |
| `vocab_v0.2.yaml`, `vocab_eval_audit_v0.1.md` | Vocabulary (draft) and decisions D1–D17 |
| S01–S03, P04, P07, PG and other sources | As cited in v0.6 and v0.7; not re-read for v0.8 |

S01–S03 are provisional source IDs outside the P01–P15 corpus (S01 CheXpert, S02 CheXbert, S03 RadGraph). Claim IDs (C-Pxx-yy) are carried over and not re-verified.

**Decision records** stay `draft` until pre-registration, when they are set to final with their `DRAFT(...)` markers resolved.

### 0.2 Labels

| Label | Meaning |
|---|---|
| **[SRC]** | Verified in a primary source (location given; carried from v0.6/v0.7 unless stated) |
| **[PROJ]** | Established in a project document (named with version and section) |
| **[CODE]** | Fact about the implementation at `c91b46b`, from the decision records |
| **[DR-nnnn]** | Settled in a repository decision record |
| **[DESIGN]** | Specified design |
| **[HYP]** | Expectation the experiment tests |
| **[INF]** | Inference, to be verified |
| **[UNKNOWN]** | Not determinable from accessible sources |
| **[DECISION]** | A choice still open; must be fixed before pre-registration (§20) |
| **[CLIN]** | Researcher-approved; clinical sign-off still required |
| **[V7-n] [CC-n] [V72-n] [W-n] [R-1…] [D-n] [S-1]** | Decided items (Appendix D) |
| ⚠ | Carried fact to confirm before citing in the proposal |

### 0.3 Issues resolved from earlier RQ versions

Carried from v0.6/v0.7: I1 (RQ1 worded "PG-style … adapted", §1.3), I2 (run-level "improvement", §11.2), I3 (trade-off test, §11.3), I4 (transfer metrics, §11.4), I5 (information asymmetry, §16), I6 (no correction across the two RQs, §11.1). I7 (patient identifiers) is **resolved**: MIMIC-CXR provides subject IDs and splits are by patient (§8.4). I8 (TEST study-runs) is unchanged.

---

## 1. Architecture overview

### 1.1 Design principles [DESIGN]

1. **The VLM is a fixed perception instrument.** One open VLM, fixed version, dtype, quantisation and decoding; never fine-tuned. It answers narrow, structured questions about an image or a crop.
2. **The procedural graph is the only thing that differs between the seed and evolved conditions.** Identical across D and F: prompts for shared node types (one template manifest); tools, models and the call cap; verifier and final-check rules; the canonical vocabulary and lexicon; the report renderer and its section order.
3. **Hybrid control, defined by invariants.**
   - *Guaranteed functions* are enforced by invariants every graph must satisfy (§3.4): every region is assessed on every path (I1), with both sides of a two-sided region read (I1b); verification before the report (I2); the report written only from evidence (I3); a final check (I4).
   - In the **seed graph** they are realised as a backbone in fixed order (§4.4). Evolution may restructure the backbone while the invariants hold.
   - *Optional checks* (zoom re-read, classifier second read, repeated probe) are either **triggered** (deterministic side trips after a region read) or **advised** (at decision points, PG's two-step way: a guidance LLM writes advice from the local 2-hop subgraph and the recent trajectory; a controller picks one graph-admissible action).
4. **Reports are rendered in code from a structured evidence record** [W-1]. In arms D/F the report is the deterministic rendering of the evidence with a fixed phrase lexicon, in a fixed section order. No model writes or checks report text. Every statement is traceable to an entry, a node and a model call.
5. **Evolution edits only the graph**, offline, between rounds [V72-1]. It works from aggregated, text-free failure statistics, using PG-style add/delete/update operations over a fixed executable library, in edit sets of any size. A candidate is accepted only if it passes the validator, the content linter, the never-editable guard and the strict gate. Prompt templates, models and the vocabulary are never evolved.
6. **One canonical internal vocabulary, mapped one-way to evaluators.** The graph, VLM schemas, evidence record and renderer use the concept IDs of the vocabulary file. Evaluators score **report text against reference text** for every arm; none reads the evidence record (§4.5, §10).

**Description for the proposal** [W-1]: "The VLM produces structured findings; the report is rendered from them with a fixed phrase lexicon."

### 1.2 Where this design follows and departs from PG

| PG mechanism [PROJ: PG analysis §C] | This design | Relation | Consequence for claims |
|---|---|---|---|
| G = (V, R, E, Φ); edge text condition / guidance / pitfalls (§C1–C3) | Same object. Conditions are **structured predicates** in a fixed grammar; guidance/pitfalls are free text checked by the linter [V72-3]. Relations `NEXT`, `TRIGGERS`, `OPTION` with structural rules (§3.4 B1) | Adapted | PG does not show relation labels to its guidance model (§C3); neither does this design |
| Locate by last action; 2-hop out-neighbourhood; full-graph fallback (§C5) | Executor always knows the current node; 2-hop outgoing neighbourhood (h = 2); no fallback needed | Simplified | PG's fallback failure mode (full-graph guidance hurt ALFWorld, PG Table 3) cannot occur |
| Separate guidance-LLM call Ψ per step (§C5) | **Retained** at decision points: 2-hop subgraph, state summary, last 3 steps → advice. The controller sees the advice, not the graph | Same | Guidance prompt adapted from PG App. B.5 |
| Ψ at every solver step | Ψ only at decision points with > 1 admissible action | Minor departure | Fewer calls; under a tight budget guidance may rarely run (§16) |
| Advice is free text | Free text plus a final line `Suggested action: <id or none>` | Minor departure | Needed for advice adherence (§10.2) |
| Soft integration; no action masking (§C5) | Controller **masked to graph-admissible actions**; invariant steps enforced by the executor | **Departure** | Results concern PG-style guidance inside a topology-constrained, safety-enforced procedure |
| Refiner contrasts raw high/low-scoring traces (§C9) | Refiner sees **aggregated, text-free failure statistics** | **Departure** (leakage control) | Less information than PG's refiner [HYP: may reduce edit quality] |
| Free add/delete of nodes and edges, several per round (§C8) | Same operations (add/delete/update nodes and edges), any number per round, over a fixed library enforced by the validator [V72-1] | **Same, within a fixed library** | PG restricts action nodes to available tools by prompt only (App. B.5 Rule 1); here the library is enforced. Remaining departure: the safety invariants |
| Structural validator, cycle policy (§C10.1) | Kept, plus schema, grammar, vocabulary, linter and never-editable guard | Extended | — |
| Gate: S_val(cand) ≥ cached S_val(incumbent), ties accepted (§C10.2) | Paired, margin-calibrated, multi-category; ties rejected | **Replaced** | Only the strict, calibrated version is ours |
| Rejection memory (§C10.3) | Kept | Same | Not ablated, as in PG |
| Expert initialisation + gated evolution (Mode 3, §C4) | Clinically informed seed + gated evolution | Same structure | §1.3 |
| Text-only tasks | Image enters only through VLM node outputs and the classifier | New domain | Graph and refiner never see pixels |
| Free-text task outputs | Findings **rendered in code from a frozen lexicon**; controlled `OTHER` free text of ≤ 8 tokens | **New** | Results apply to a vocabulary-constrained, template-rendered procedure (§16) |

### 1.3 Fidelity of the RQ1 comparison to PG's Mode 1 vs Mode 3

| Aspect | PG Mode 1 vs Mode 3 [PROJ: PG analysis §C4, §F2] | This study | Match? |
|---|---|---|---|
| Starting point | Expert prior | Clinically informed seed graph | ✓ |
| Evolution schedule | Iterative between batches; frozen at test | Same | ✓ |
| Held-out test never used in evolution | Yes | Yes | ✓ |
| Refiner input | Raw trajectories (tail-truncated) | Aggregated, text-free statistics | ✗ |
| Edit space | Free topology and attribute edits | Add/delete/update of nodes and edges, any number per round, over a fixed library, under I1–I4 and I1b; vocabulary fixed [V72-1] | ✓ (with invariants) |
| Gate | ≥ cached score, ties accepted | Paired, margin, category guards, ties rejected | ✗ |
| Guidance generation | Separate Ψ from 2-hop subgraph + trajectory | Same, at decision points only | ✓ |
| Action integration | Soft | Masked to admissible actions; invariant steps enforced | ✗ |
| Repetitions | One run per mode | Three evolution runs | Stronger |
| Test size | MultiChallenge n = 56; HotpotQA n = 1,000 | Power-based n (§11.5) | Stronger |
| PG's own result | MultiChallenge: Mode 3 92.86 vs Mode 1 58.93. HotpotQA F1: 76.34 vs 76.61 | To be measured | — |

**Reading** [DESIGN]: structurally the same as Mode 1 vs Mode 3; the evolution mechanism is adapted in refiner input and gate; the edit space matches PG except for the safety invariants. RQ1 tests **PG-style validation-gated self-evolution, adapted from Procedural Graphs** (decided 2026-10-16).

---

## 2. Roles of the components

| Component | Model / code | Sees | Produces | Never does |
|---|---|---|---|---|
| **VLM (perception)** | One open VLM, 4–8B; **MedGemma-4B for PILOT** (§12.1) | Full frontal image **or** a patient-side hemithorax crop; the covered regions' question sets; the output schema; the quality note for flagged regions | JSON with two blocks [DR-0004; DR-0010]: **findings** (concept ID or `OTHER`, assertion without `absent`, side, zone) and **yes/no** answers for the region's pertinent-negative concepts (the only source of `absent`). Severity is not asked; code sets `n/a` (§4.5). Parsed item by item | See other regions' answers, the reference, the graph or the report |
| **Guidance LLM (Ψ)** | The VLM in text mode (§12.1), temperature 0 | Arms D/F: 2-hop outgoing subgraph edge text grouped by hop, state summary, last 3 path steps. Arm B: generic tool descriptions instead of the subgraph | Free-text advice, length-capped (§20 #26), ending `Suggested action: <id or none>` | See the image or reference; choose the action; assert findings (such advice is discarded) |
| **Controller (PG's solver role)** | The VLM in text mode, temperature 0 | State summary, advice, the admissible action list, the non-reserved budget after this DECIDE node's own 2 calls [CC-6]. **Not** the graph | One admissible action with a one-line reason | Assert or change findings |
| **Procedural graph** | JSON object + deterministic executor | — | Node structure and order (subject to invariants), triggered and advised checks and their conditions, verifier variant, edge text, loop bounds | Contain patient or prevalence content (linter); reference concepts outside the vocabulary |
| **Second-read classifier** | TorchXRayVision `densenet121-res224-all`, hash-pinned [S-1; DR-0019] | Full image | Per-label probabilities mapped to concept IDs through a fixed table with per-label thresholds (§20 #39). Becomes `support` on entries of the SECOND_READ node's **target concepts** only | Write text; add an entry |
| **Crop tool** | Code (fixed geometry) | Full image | Patient-side hemithorax crops [V7-14] | Any learned processing |
| **Evidence verifier** | Code rules + one **advisory** text-LLM review (§20 #47) | Evidence record (entries with support), quality flags | Conflicts; resolved, hedged (`indeterminate`) or side-`n/a` entries. The LLM review only adds `llm_flag` conflicts, counted and never changing an entry [DR-0010] | Add an entry; create `absent` |
| **Report renderer (GENERATE_REPORT)** | **Code only; no model call** [W-1] | Evidence record only (§5.1) | Sentences, each citing entry IDs, rendered from the lexicon in the fixed section order (§2.1 below) | See the image; state a negative not allowed by §4.5; write "no finding" |
| **Final checker (FINAL_CHECK)** | **Code repairs and checks only; no model call** [W-2] | Report + evidence record | Pass/fail per check; failing checks recorded (§5.5) | Use the reference; replace the report |
| **Refiner (evolution only)** | Same text LLM (§20 #5) | Aggregated failure statistics, current graph, executable library, rejection memory | One operation set per round (any size) as JSON (§7.3) | See report text, references, study IDs; edit never-editable fields |
| **Gate and test evaluators** | Different evaluators (§10) | Generated report **text** + reference **text** | Error counts by category | Run at inference; read the evidence record |

The VLM never sees earlier answers, so second reads are independent; anchored re-reads would hide confident errors (C-P13-05).

**Where the models act** [CODE; DR-0010]:
- The VLM decides which findings are recorded.
- The guidance LLM and the controller decide which advised checks run.
- Every other change is made by **code rules**: verifier resolutions, which negatives may be written, report wording and order, final-check repairs.
- The verifier's text-LLM review produces counted `llm_flag` conflicts and changes nothing.

The proposal must describe the verifier and final check as code rules (with one advisory LLM flag in the verifier); "LLM verification" would overstate them.

### 2.1 Report section order [W-1; DR-0010]

The renderer's order is a code parameter, not template text: finding sentences grouped by region in the **coverage-list order of the vocabulary**, then negatives (in the vocabulary's concept order), then limitation sentences (in coverage-list order).
- It is independent of the graph's region order, so evolution reordering region reads leaves the report order unchanged.
- A finding sentence citing entries from several regions goes under the first of them in coverage-list order; within a region, sentences keep the order their first entries were recorded.
- The order is recorded in the run manifest.

---
## 3. Graph representation

### 3.1 Schema [DESIGN; fields as implemented, DR-0003, DR-0008, DR-0019]

```json
{
  "graph_id": "seed-v0-draft",
  "parent_id": null,
  "schema_version": "1.1",
  "vocabulary_version": "0.2.0-draft",
  "vocabulary_sha256": null,
  "cycle_policy": {"allow_cycles": true, "max_revisits_per_node": 1},
  "coverage_list": ["airway_mediastinum", "lung_right", "lung_left", "pleura",
                    "heart", "bones_soft_tissue", "devices"],
  "budget": {"max_calls": "<set from P0>", "reserved_for_guaranteed": 15},
  "nodes": [
    {"id": "assess_pleura", "type": "ASSESS_REGION", "covers": ["pleura"],
     "operation": "vlm_query", "input": "full_image",
     "prompt_template": "assess_region:pleura",
     "output_schema": "region_findings_v2:pleura", "max_calls": 2},
    {"id": "zoom_effusion_left", "type": "ZOOM", "crop": "crop:left",
     "concept": "PLEURAL_EFFUSION"},
    {"id": "second_read_heart", "type": "SECOND_READ", "concepts": ["CARDIOMEGALY"]},
    {"id": "decide_pleura", "type": "DECIDE"},
    {"id": "verify", "type": "VERIFY_EVIDENCE", "variant": "V1_independent_support"}
  ],
  "edges": [
    {"source": "assess_pleura", "target": "zoom_effusion_left", "relation": "TRIGGERS",
     "condition": "any(e.concept=='PLEURAL_EFFUSION' and e.side in ['left','bilateral','n/a'] and e.assertion=='indeterminate')",
     "guidance": "Re-examine the left costophrenic region on the left-hemithorax crop before recording.",
     "pitfalls": "Do not change an entry unless the re-read is independent and agrees with another source."},
    {"source": "zoom_effusion_left", "target": "decide_pleura", "relation": "NEXT"},
    {"source": "assess_pleura", "target": "decide_pleura", "relation": "NEXT"}
  ]
}
```

- **Identity.** `graph_id` matches `^[a-z0-9]+(?:[.-][a-z0-9]+)*$`, ≤ 64 characters. The seed is `seed-v0-draft` until P0 and M2b; a frozen seed gets a new ID (e.g. `seed-v1`), registered as a child of the draft [DR-0008; DR-0012 D13].
- **Vocabulary.** `vocabulary_version` is free text; the hash is `vocabulary_sha256` (64 lowercase hex), required at freezing and compared with the vocabulary file by B9.
- **Budget.** `max_calls` is an integer set from P0; a placeholder fails B5 and is refused by the executor and by freezing. `reserved_for_guaranteed` holds the reserve at START, written by the graph builder and checked by the validator [V7-13]. The reserve is computed once per graph as a per-node table and read at every step [CC wording, v0.7.1 §3.1].
- **SECOND_READ targets** [S-1]: `concepts` lists the concepts the read targets (optional in the model, so older files load; schema stays `1.1`).
- **Relations:** §3.4 B1.

### 3.2 Node library [DESIGN; costs DR-0009 as amended]

| Type | In seed? | Protected by | Operation | Worst-case calls (B5) | Output |
|---|---|---|---|---|---|
| `START`, `END` | yes | Structure | — | 0 | — |
| `QUALITY_CHECK` | yes | **Not protected:** removable and restorable, not conditional [V7-2] | VLM: projection, rotation, inspiration, penetration, and the coverage regions affected, **each with a reason** from a fixed list (`cut_off`, `overlying_object`, `rotation`, `exposure`, `motion`; draft) [DR-0010, 2026-11-20]. How flags act: §5.3 | 1 | `quality_v1` |
| `ASSESS_REGION` | yes, one per region | I1, I1b | VLM on the full image or a patient-side hemithorax crop. `covers` lists 1+ regions; the template asks every covered region's question set (covers joined with `+`) | `max_calls` = **2** (1 + one stricter retry) [V7-3] | `region_findings_v2:<covers>` |
| `DECIDE` | yes, one per region | — | If > 1 admissible action: guidance LLM, then controller. If only `proceed`: no calls | 2 with an `OPTION` edge, else 0 | advice, action id |
| `ZOOM` | optional | — | VLM on a hemithorax crop; one targeted question about one concept; prior answer not shown | 1 | `targeted_answer_v2` |
| `SECOND_READ` | optional | — | Classifier on the full image, fixed per-label thresholds; support only for the node's target concepts [S-1] | 1 tool call | probabilities → concept IDs → support |
| `PROBE` | optional; **not in the seed** | — | Same targeted question k times, k ∈ {3, 5}, at a fixed temperature with a per-study seed [V7-15] | k | answer distribution |
| `RECORD` | yes, **once, before VERIFY** | Executor | Code: bilateral merge (R6). Answers are recorded inside ASSESS_REGION, ZOOM and PROBE [DR-0012 D2] | 0 | — |
| `VERIFY_EVIDENCE` | yes | I2 (existence); variant evolvable (§5.4) | Code rules + one advisory LLM review | 1 | conflicts, resolutions |
| `GENERATE_REPORT` | yes | I3 (evidence-only input; not evolvable) | **Code rendering** of the evidence with the lexicon, in the fixed section order (§2.1); no model call [W-1] | **0** | sentences with entry IDs |
| `FINAL_CHECK` | yes | I4 (existence; variant F1) | **Code repairs and code checks**; no model call, no regeneration, no fallback [W-1, W-2] | **0** | pass/fail per check |

**Template library (fixed; never evolved)** [DR-0009; DR-0012 D11; DR-0017]. The manifest `graphs/templates.txt` lists every template ID the seed and evolution may use; `graphs/arm_templates.txt` lists arm A's (`arm_a_findings_v1`) and arm B's (provisional). Template **text** lives only in template-set files, is tuned on PILOT, and is frozen at M3 (§9.4). The draft set `templates-v0.1` follows prompt template design v0.2 (rules G1–G9; T1–T6, with T2 and T3 superseded by §2.1).

| Family | IDs | Used by |
|---|---|---|
| Fixed runner IDs | `quality_v1`, `guidance_v1`, `controller_v1`, `second_read_v1` (a tool, not a prompt) | Seed |
| Verifier variants | `verifier:V1`–`V3` | Seed (V1); evolution |
| Single regions | `assess_region:<region>` × 7 | Seed |
| Merges (§20 #21) | `assess_region:lung_right+lung_left`, `assess_region:pleura+lung_right+lung_left` | Evolution |
| Side crops | `assess_region:lung_right:crop_right`, `…:lung_left:crop_left`, `…:pleura:crop_right`, `…:pleura:crop_left` | Evolution (pleura crops only once F-1–F-4 are done, §3.4) |
| Stricter retry | `<id>:strict` for each ASSESS_REGION ID | Seed, evolution |
| Zoom | `zoom:<concept>` for the 7 active lung and pleura concepts | Seed (4 concepts), evolution |
| Probe | `probe:<concept>` for all 11 active concepts | Evolution after V7-15; P1 |

Retired [W-1, W-2]: `report_writer_v1`, `final_check:F1`, `final_check:F2`, `final_check:F4` (and `final_check:F3`, V7-5).

**Region-read variants** [DR-0020]. Sets V1–V4 extend `templates-v0.1` (V0) and change only the region-read templates (a description before the answers; "absent" listed first and seen findings only; yes/no concepts left out of the findings list; V4 = V3 plus two lines, without the heart-width line). Which set P0 and M3 use is open (§20 #48). Every variant is a draft and is tuned on PILOT only.

- Each region's **question set** is generated from the vocabulary: (a) a structured findings list constrained to the region's concepts plus `OTHER`; (b) explicit yes/no questions only for the region's pertinent-negative concepts (D12).
- Multi-region templates take the **union** of the covered question sets (hollow-coverage safeguard). Side-crop templates restrict `side` to the crop's side.
- Evolution chooses *which* template a node uses through `covers` and `input`; it never writes template text or question sets.

**Region list and coverage scope** [DECISION; scope extensions are **[CLIN]** (D17)]:

| Region | Coverage scope (written into the region template) |
|---|---|
| airway_mediastinum | Trachea, mediastinal contours, **hila** |
| lung_right / lung_left | Lung parenchyma of the patient-side hemithorax, incl. apex and base; the vocabulary also lists **retrocardiac lung** for lung_left [CLIN] |
| pleura | Pleural spaces, **costophrenic angles and diaphragm** |
| heart | Cardiac size and contour |
| bones_soft_tissue | Ribs, clavicles, spine, shoulders, chest-wall soft tissue, **visible upper abdomen** |
| devices | Tubes, lines, implanted devices |

**The coverage list is fixed.** Evolution can change how regions are grouped, ordered and read, never remove one from coverage (I1). I1 guarantees regions are examined, not that every possible finding is asked about (§16).

**Crop geometry and laterality** [V7-14; DR-0016]:
- Crops are the **two patient-side hemithoraces**, cut at the original resolution. Zone and costophrenic crops are an optional extension, only with their own pre-tested templates.
- Crops are named by *patient* side (`crop:right`, `crop:left`); the patient's right is on the viewer's left. An integrity test asserts the mapping.
- Fractions: the image halves at the vertical midline, full height (`DRAFT(spec§3.2)`). Display orientation is checked manually on 50 PILOT images at M0 (§8.3).

### 3.3 Condition language [DESIGN; grammar DR-0006]

Conditions are predicates over the state in a restricted expression language. Concept literals must be **active** concepts (or `OTHER`). No LLM evaluates conditions, so routing is deterministic and auditable and evolution cannot exploit LLM noise; some clinically natural conditions are inexpressible.

- **Syntax:** Python-3.11 expression syntax under a whitelist: `and/or/not`; one comparison per expression with `== != < <= > >=` and `in [list]`; integer ordering only; no `not in`, arithmetic, floats or nested quantifiers; ≤ 1,000 characters, depth ≤ 32. Parsed into own nodes and interpreted, never evaluated.
- **Evidence quantifiers:** `any(...)`, `all(...)`, `count(...)` over entries (implicit `e`). Fields: `concept`, `assertion`, `side`, `zone`, `severity`, `source_node`, `region`, `agreeing_support`.
- **State functions:** `region_status('<region>')` (a region missing from the state raises, never guesses); `calls_remaining()` = cap − calls used (the reserve is not visible to conditions).
- **Errors:** an evaluation error is a system failure, never `false`.
- **What is frozen** [V72-2]: the **grammar** is fixed at pre-registration (§20 #10). Evolution may write any expression in it.

### 3.4 Invariants checked on every graph [DESIGN; DR-0009]

The validator runs every check on every candidate graph before the gate and collects **all** failures by check ID. Path checks that cannot run are **skipped**, and skipped counts as not ok. A failing candidate goes to rejection memory with the failing checks named.

**A. Guaranteed-function invariants:**

| # | Invariant | Formal check |
|---|---|---|
| **I1 Coverage** | Every coverage region is assessed on **every** path | `coverage_list` equals the vocabulary's region set (order not meaningful). For each region ρ and each simple START→END path p, some `ASSESS_REGION` on p has ρ ∈ `covers`. Edges into `ASSESS_REGION` nodes are unconditional |
| **I1b Side coverage** [V72-4, F-3] | Both sides of a two-sided region are read on every path | For every coverage region whose allowed sides include both `right` and `left`, on every simple START→END path: some ASSESS_REGION covering it reads `full_image`, or ASSESS_REGION nodes covering it read **both** `crop:right` and `crop:left`. Edges into them are unconditional. **Not yet implemented (B2.28)** |
| **I2 Verification before report** | Every path reaches `GENERATE_REPORT` and passes a `VERIFY_EVIDENCE` after its last `ASSESS_REGION` | Path check |
| **I3 Evidence-only report** | `GENERATE_REPORT`'s input is the evidence record only | The node type has no input field; a file giving it one fails I3 |
| **I4 Final check** | Every path from `GENERATE_REPORT` to END passes a `FINAL_CHECK`, and no FINAL_CHECK precedes GENERATE_REPORT | Path check + variant whitelist: **F1 only** [W-1] |

**B. Structural and safety checks:**
1. **Loadable and well-formed.** Valid JSON; known node types and fields; fixed vocabularies for relations (`NEXT`, `TRIGGERS`, `OPTION`), operation (`vlm_query`), inputs (`full_image`, `crop:right`, `crop:left`), ZOOM crops, PROBE k ∈ {3, 5}, verifier variants V1–V3. Relation rules: `NEXT` edges unconditional; `TRIGGERS` has a condition and leaves ASSESS_REGION; `OPTION` leaves DECIDE; `TRIGGERS` and `OPTION` lead only to ZOOM, SECOND_READ or PROBE; a triggered node's only out-edge is one `NEXT` to the triggering node's `NEXT` target; **every node except END has exactly one `NEXT` edge**; **ASSESS_REGION `max_calls` = 2** [V7-3].
2. Endpoints exist; one START and one END; unique node IDs; every node reachable from START and has a path to END.
3. Optional nodes only on edges leaving `ASSESS_REGION` or `DECIDE`.
4. Cycles only through optional nodes: every node on a cycle is optional, DECIDE or RECORD, and every cycle contains an optional node; `max_revisits_per_node` ≤ 1.
5. The worst-case START→END walk (each node at most 1 + `max_revisits_per_node` times; §3.2 costs; triggered side trips folded into the triggering node) is ≤ the call cap. A placeholder cap fails, and so does a search over 100,000 walks.
6. Every condition parses and references defined state fields; `e.source_node` literals are node IDs of the graph.
7. Every ASSESS_REGION template is in the manifest; its output-schema ID is `region_findings_v2:<covers joined by +>`; the vocabulary accepts its covers and crop side; the template ID names the node's own covers and input (`assess_region:<covers>[:crop_<side>]`) [V7-3].
8. Content linter passes on all edge text (§7.4).
9. Every concept ID in conditions, ZOOM/PROBE parameters and edge text is **active** (`OTHER` allowed in conditions); `vocabulary_sha256` matches the vocabulary (a missing hash passes only for draft graphs). **SECOND_READ** [S-1]: at least one target, none twice, each active, each covered by the classifier table, each asked by the region it hangs off (the TRIGGERS source, or each ASSESS_REGION whose NEXT edge enters the DECIDE). Without the table, B9 is skipped for a graph with a SECOND_READ.

**Implementation note.** Invariants use explicit enumeration of simple paths; B4 excludes cycles through mandatory nodes, so cycles cannot break order checks. The seed has 30 nodes. Every check has a hand-made violating fixture that fails that check and no other; the I1b fixture is pending (B2.28).

**Runtime counterpart.** A node can still fail at run time (e.g. parse failure → `not_assessed`). That does not violate I1, a property of the graph; it is reported through region coverage (§10.2).

---
## 4. State tracking, node behaviour and transition logic

### 4.1 State object [DESIGN; fields as implemented]

```text
State
  study_id (keyed hash, §8.3), split, arm, run (evolution run r; arm F only),
  graph_id, vocabulary_version
  image_ref                                  # SHA-256 of the image file
  quality {projection, rotation, inspiration, penetration,
           flags[]: coverage regions flagged (with a valid reason; §5.3)}
  regions{region: {status: pending|assessed|not_assessed,
                   queried_concepts[], not_assessed_concepts[]}}
  evidence[]: EvidenceEntry
  conflicts[]: {entry_ids, type, status: open|resolved|downgraded}
  budget {calls_used, calls_reserved, tokens_in, tokens_out}
  path[]: {step, node_id, action?, call_id?, outcome}
  failures[]: {step, node_id, code, detail}                   # §5.2 codes
  derived {study_normal: true|false|undetermined}             # rule R-D5
  report {text, version,
          sentences[]: {text, entry_ids[], kind: finding|negative|limitation,
                        region (limitation sentences only)},
          final_check{coverage, traceability, contradiction, laterality,
                      negative_provenance}}                   # each true|false|null
  report_versions[]

EvidenceEntry                                  # immutable; changed only by replacement
  entry_id        # <call_id>:<index> | merge:<right_id>+<left_id>
  concept: <active concept ID> | OTHER
  other_text: <= 8 whitespace tokens, checked (only if concept == OTHER)
  assertion: present_definite | present_probable | indeterminate | absent
  side: right | left | bilateral | midline | n/a
  zone: upper | middle | lower | diffuse | n/a
  severity: n/a                                # D13; not asked of the VLM
  region: <region where recorded>              # never used to attribute merged entries
  source_node, input: full_image | crop:right | crop:left
  call_id | derived_from[]                     # exactly one of the two
  support[]: {source: vlm_crop | classifier | probe,
              agrees: bool, assertion?, side?, call_id?}
```

Notes [DR-0005, DR-0010]:
- **`absent` entries exist only for concepts asked as yes/no questions** in that region.
- **A yes/no entry's side records the scope of the question:** the region's side when the region fixes one (the lungs), the crop's side on a crop read, otherwise `n/a`.
- **Side and zone `n/a`** are allowed wherever the region or crop does not fix them (vocabulary v0.2).
- **Region of derived entries:** for ZOOM/PROBE entries, the most recent ASSESS_REGION on the path whose question set asks the concept; for merged entries, the right-side source's region.
- **Region status over a path:** a successful read sets `assessed`, which wins over a later failed read; a failure after a success adds only the region's unqueried concepts to `not_assessed_concepts`.

### 4.2 Node contract [DESIGN]

Each node implements `run(state) → (state', outcome)` with outcome `ok | parse_fail | refused | budget_exhausted | error`. It:
- **reads only its declared inputs.** For anything reaching a model this is enforced by the backend request types, which carry only the fields §5.1 allows (no image for text models; no prior answer for ZOOM). A template is rendered only from the fields of its own request [DR-0016];
- **writes only its declared fields.** The executor owns `path`, `budget`, `failures`; the §4.5 and §5.4 rules are unit-tested;
- **logs every model call** (§12.3), including retries, failed calls and calls made before an exception [B2.4].

### 4.3 Transition logic [DR-0007; DR-0009]

```text
execute(graph, study) -> State:
  refuse before any call if: budget placeholder, missing runner, unparsable condition
  for attempt in 1..2:                                  # §5.2 system_fail rule
    s = init_state(study, graph)                        # every coverage region 'pending'
    node = START
    while node != END:
      if node.type == DECIDE:
        A = admissible(graph, node, s)                  # + "proceed"
        if |A| == 1: action = "proceed"                 # no model calls; decision logged
        else:
          g_ctx  = (subgraph_hops(node, h=2), s.summary(), s.path[-3:])
          advice = guidance.generate(g_ctx)             # error -> "", guidance_fail
          if asserts_finding(advice): advice = "", advice_discarded
          action = controller.choose((s.summary(), advice, non_reserved_budget_after_decide), A)
                                                        # inadmissible or error -> proceed, invalid_choice
          log_decision(advice, suggested, action, adherence)
        node = target(action)                           # an OPTION target returns by NEXT
      else:
        if worst_case(node) > calls_remaining: budget_exhausted -> §5.2
        s, outcome = run(node, s); handle_failure(outcome, s)
        for each TRIGGERS edge of node, in file order:   # conditions read once, on s now
          if condition(s) and enterable(target) and affordable(target): run side trip(target)
          elif condition(s) and not affordable: log budget_floor
        node = the single NEXT target of node
    s.derived.study_normal = derive_study_normal(s)
    return s
```

- **Admissible actions at DECIDE:** `OPTION` edges whose condition holds, plus `proceed`. An option is admissible only if its target and the DECIDE node can be (re-)entered (revisit cap), and its worst-case cost plus the DECIDE node's own 2 calls fits within calls remaining minus the reserve of the continuation. An option refused at the reserve although its condition held is logged `budget_floor`.
- **Controller budget** [CC-6]: the non-reserved budget **after** this DECIDE node's own guidance and controller calls.
- **Reserve:** the worst-case cost of the invariant-guaranteed nodes still ahead (ASSESS_REGION, VERIFY_EVIDENCE, GENERATE_REPORT, FINAL_CHECK), maximised over simple paths; computed once per graph as a per-node table and recorded in `budget.calls_reserved`. For the seed it is **15 at START** (7 × 2 + 1 + 0 + 0) [W-2]. QUALITY_CHECK is not protected and not reserved.
- **Every true trigger fires,** in file order; conditions are read once, right after the triggering node. Edge order matters only under budget pressure; every refusal at the reserve is logged.
- **Revisit cap:** a node can be entered 1 + `max_revisits_per_node` times. A trigger or option refused at the cap is skipped without a record; entering a mandatory node past the cap is a system failure.
- h = 2 and a window of 3 steps follow PG (§C5).
- **Guidance prompt:** `guidance_v1`, adapted from PG App. B.5 (p. 22) (`DRAFT(spec§4.3)` until compared on PILOT). Advice may recommend procedure only. **Post-check:** a sentence asserts a finding if it contains an active concept's display name or synonym with a phrase from a fixed list (including hedges "possible", "likely", "probable") or "no <term>"; such advice is discarded and the raw text kept in the decision log. Advice length cap: §20 #26.
- **Serialisation:** hop-grouped edge text without relation labels; each line `<source> -> <target>: <guidance> <pitfalls>`; node IDs appear so the guidance LLM can name an action.
- **Which form a check takes is evolvable:** `TRIGGERS` edges fire deterministically; `OPTION` edges are advised.

### 4.4 Seed backbone and what evolution may change

**Seed graph `seed-v0-draft`** [DR-0012 as amended; registered `draft`, not runnable until the cap is set from P0]:

`START → QUALITY_CHECK → [ASSESS_REGION_i → (triggered checks) → DECIDE_i (→ advised check)]×7 → RECORD → VERIFY_EVIDENCE(V1) → GENERATE_REPORT → FINAL_CHECK(F1) → END`

| Element | Content | Basis |
|---|---|---|
| Region order | airway/mediastinum → right lung → left lung → pleura → heart → bones/soft tissue → devices **[CLIN]** | DR-0012 D1 (coverage-list order) |
| Inputs | All seven regions on the full image | D4 |
| RECORD | Once, before VERIFY (bilateral merge only) | D2 |
| Decision points | A DECIDE after every region; four have only `proceed` and cost nothing | D3 |
| Triggered checks | From the pleura read: hemithorax ZOOM for **pleural effusion** or **pneumothorax** when `indeterminate` with side left, right, bilateral or `n/a` (4 ZOOMs) | D5 |
| Advised checks | Right and left lung: hemithorax ZOOM for **consolidation** or **lung lesion** when `indeterminate` (4 ZOOMs). Heart: **SECOND_READ targeting CARDIOMEGALY** when cardiomegaly is `present_probable` or `indeterminate` **[CLIN]** [S-1] | D6 |
| No PROBE | Keeps arm D deterministic at temperature 0 (§6.2 step 3) | D7 |
| Variants | V1, F1 | D8 |
| Edge text | Procedural only; passes B8 and B9 **[CLIN for wording]** | D9 |
| Worst case / reserve | **29 calls / 15 at START** [W-2]; the call cap must be ≥ 29 | DR-0012, amendment 2026-11-19 |

**Property of the seed** [V7-17; CC-5]: under V1, the SECOND_READ at `decide_heart` can change a cardiomegaly entry only through a `finding_vs_yes_no` conflict (confirmed by the consistency check, C.2.2). It stops holding if evolution adds another read of the concept (e.g. a cardiomegaly PROBE).

**What would count against the seed** (DR-0012): frequent `budget_floor` in P0; advised options almost never admissible (arm D effectively a checklist); zooms rarely changing an entry. The first two threaten RQ2's validity and are reported from P0 (§14 M2); the third is evidence for evolution to prune checks.

| Allowed change (examples) | Invariant that still holds |
|---|---|
| Two lung nodes merged into one `covers: [lung_right, lung_left]` node | I1 |
| Pleura split into right and left nodes on patient-side crops (once F-1–F-4 are done) | I1, I1b |
| A lung node's input switched to its own-side hemithorax crop | I1, I1b |
| Regions reordered | I1 |
| `QUALITY_CHECK` removed or restored | none protects it |
| Verifier switched from V1 to V2 | I2 |
| A new DECIDE node with an OPTION edge to a ZOOM | B1 |

| Rejected change | Check broken |
|---|---|
| Delete the heart node with nothing else covering the heart | I1 |
| Assess pleura only if lungs are abnormal | I1 (unconditional-edge rule) |
| Pleura read on one crop only, with no full-image or opposite-crop read on some path | I1b |
| Delete the verifier | I2 |
| Give GENERATE_REPORT an input | I3 |
| Final-check variant other than F1 | I4 |
| Condition referencing a concept not in the vocabulary | B9 |
| A node with two unconditional successors | B1 |

### 4.5 Canonical vocabulary and assertion states [DESIGN; D2–D15]

**Source of truth:** the vocabulary file `vocab_v0.2.yaml` (in this folder; `frozen: false`; hash in `SHA256SUMS`). It becomes `vocab-1.0.0` when frozen at **M2b**.

**Concept layer (D2).** Stable concept IDs, at or finer than CheXpert granularity, each mapping **many-to-one** to at most one CheXpert label. The 14 CheXpert labels are only an evaluation mapping target [SRC]: no side, severity or location (S02 §3.1); No Finding derived (S01 "Mention Aggregation"); Pneumonia a clinical diagnosis (S01); Support Devices one of the 14 (S02 §3.3).

| Status | Concepts | Use |
|---|---|---|
| `active` | Cardiomegaly, Enlarged cardiomediastinum, Lung opacity (generic), Consolidation, Atelectasis, Edema, Lung lesion, Pneumothorax, Pleural effusion, Fracture, Support device | Asked by region templates; writable. Device subtypes §20 #38 |
| `mapping_only` | Pleural Other | No VLM question |
| `excluded` | Pneumonia (D7) [CLIN] | Never asked; never written, including as OTHER text [V7-9]; excluded from the gate; reported on TEST via GREEN |
| `derived` | No Finding (D5) | `study_normal` only; never written, including as OTHER text |
| `candidate` | Extension concepts | Inactive until the D9 frequency audit and clinical approval; terms blocked in edge and OTHER text |
| `other` | `OTHER` | Controlled free-text escape (below) |

**Assertion and status states (D2–D5):**

| State | Level | Created by | Written in report? | Expected evaluator view |
|---|---|---|---|---|
| `present_definite` | Entry | VLM affirmation; verifier resolution toward a supported present read | Yes, lexicon phrase | CheXbert positive |
| `present_probable` | Entry | VLM "probable"; carried by merge or grouping (less certain wins) or a verifier resolution | Yes, hedged phrase | CheXbert positive or uncertain — **verify (D14)** |
| `indeterminate` | Entry | VLM "uncertain"; an unresolved conflict; a disagreeing crop/probe read without backing; a split probe; a quality flag in `hedge` mode (present entries only); a `certainty_mismatch` downgrade; any resolution toward `absent` (R4) | Yes, hedged phrase | CheXbert uncertain; RadGraph OBS-U (S03 §3) |
| `absent` | Entry | **Only** an explicit negative yes/no answer to a question asked in that region | Only as a **stateable negative** (R3w) | CheXbert negative; RadGraph OBS-DA |
| `not_queried` | Implicit | Concept not in the node's question set | **Never** | Blank |
| `not_assessed` | Region and concept | Parse failure or refusal after the retry (§5.2) | Fixed limitation sentence (D4); never as normal or absent | Blank |
| `not_mentioned` | Report only | Concept absent from the final text | — | CheXbert blank (analysis only) |

**Hard rules** (numbered as in the vocabulary file):
- **R1 No conversion to absent.** No code path converts `not_queried` or `not_assessed` into `absent`; `absent` comes only from yes/no answers. Tested across all nine (region status × query status) cases.
- **R2 OTHER never absent.** Enforced on construction and replacement of entries, in the schema and by the loader.
- **R3 Negative provenance.** A negative sentence must trace to an `absent` entry of an explicitly queried pertinent-negative concept; otherwise FINAL_CHECK removes it and logs `unsupported_negative`. Expected to be zero: the renderer writes only stateable negatives, so a non-zero count is a bug [W-1].
- **R3w Stateable negatives (stricter than R3)** [DR-0005; DR-0010]. "No {display}." is written **once per concept**, unsided, only if every region whose yes/no list includes the concept answered `absent`, no `present_*` or `indeterminate` entry of the concept exists anywhere, and no asking region is quality-flagged. Sided negatives are not written until a sided phrase passes the D14 round trip (§20 #52, M2b).
- **R4 Verifier no additions.** The verifier never adds entries and never creates `absent`.
- **R5 No "no finding".** The writer never writes "no finding" (also as OTHER text).
- **R6 Bilateral merge (RECORD)** [DR-0005; V72-4 F-2]. One `bilateral` entry is created when a concept has **exactly one** right and **exactly one** left `present_*` entry, both side-fixed by their read, and no `bilateral` entry exists. Side-fixed means the region allows one side (the lungs) **or the read used a hemithorax crop** (F-2, **not yet implemented**: B2.7). If any `present_*` right/left entry of the concept is not side-fixed, the concept is not merged. The merged entry takes the less certain assertion, `derived_from = [right, left]`, zone and severity if equal, else `n/a`. Never merged: OTHER, `indeterminate`, `absent`; right + left FRACTURE or SUPPORT_DEVICE.
- **R7 Side never guessed.** An unresolved side conflict sets side `n/a` and flags the entry (`side_conflict`), in every verifier variant.
- **R-D5 `study_normal`** [V7-1]: (1) `false` if any entry (including OTHER) is not `absent`; (2) otherwise `undetermined` if any vocabulary region is missing, not `assessed`, or has an unanswered pertinent-negative question; (3) otherwise `true`. Descriptive only; never written.
- **Owner region (D10).** Each concept has one owner region (for attribution, §7.2) and optional secondary regions.

**`OTHER` mechanism (D9)** [DR-0010; V7-9]:
- **Constraints:** ≤ 8 whitespace tokens; region required; side optional; assertion ∈ {present_definite, present_probable, indeterminate}; no zone or severity; never merged.
- **Runtime checks:** the B8 linter lists (no numbers, study IDs, prevalence or co-occurrence wording, no terms of non-active concepts); no text starting with a negation cue; no term of an excluded or derived concept. Failing text is dropped and logged `concept_unmapped`.
- **Active concept named in the wrong region:** recorded as OTHER with that text and rendered "There is consolidation."; its rate is reported separately (§10.2).
- **Gate visibility:** OTHER has no CheXpert mapping, so the aggregator counts it `untraced` (§7.2), but the gate's labeler reads report text, so OTHER text naming a gate finding **is** scored.
- **Rendering:** trailing full stops of the OTHER text are dropped before rendering; the evidence keeps the text as given [DR-0010, 2026-11-20].
- **Freezing:** the vocabulary is frozen; evolution cannot add concepts.

**Lexicon (D14)** [DR-0010]:
- **Contents:** one canonical phrase pattern per assertion and one limitation sentence per region, in the vocabulary file.
- **Rendering:** `{side_adj}` is right/left/bilateral, empty for midline and `n/a`; the zone phrase is omitted for `n/a` and diffuse; OTHER uses its text with the assertion's phrase; negatives are "No {display}.".
- **Same (concept, side) from several regions** is written once.
- **Devices** [W-3, CLIN]: a concept's definite devices on any sides form one sentence ("{subtype_display} is present."), citing all of them; probable or possible devices keep their sided sentences.
- **Unsided entries** [DR-0010; W-3, CLIN]: an unsided entry joins a sided sentence of its concept if it is the same or less certain; with both a right and a left sentence it is cited by both when it is the same or less certain than each. Joining never raises a sentence's certainty; an entry that cannot join gets its own sentence and `unsided_written_separately` is logged.
- **Round-trip test (M2b):** every phrase is run through CheXbert and RadGraph and the resulting label recorded. A software test of our own phrases, not evaluator validation. Phrases are frozen before any arm result and **never tuned against evaluator scores**. Not yet run; the lexicon is `status: draft`.
- **Second lexicon** [V7-11]: same contents, independent wording, written on PILOT for the lexicon-swap analysis (§11.6 item 10); frozen before any arm result, round-trip-tested, never used for primary scoring.

---
## 5. Information flow, uncertainty, failures, coverage, consistency

### 5.1 Information passed between steps [DESIGN]

| From → To | Passed | Withheld (why) |
|---|---|---|
| Executor → VLM (region) | Image or hemithorax crop; covered regions' question sets (union for merged nodes); output schema; quality note for flagged regions | Other answers, classifier output, evidence (independence) |
| Executor → VLM (zoom, probe) | Crop (zoom) or full image (probe); one targeted question about one concept | Earlier answer (anchoring) |
| VLM → state | Parsed items as entries tagged with source node, input and call ID. Zoom/probe results become support on existing entries, or a new non-absent entry if none matches | Raw text kept in the log only |
| State + graph → guidance LLM (D/F) | State summary (region status; entries as concept, assertion, side; open-conflict count), last 3 steps, 2-hop subgraph text | Image, reference, other studies |
| State + tool list → guidance LLM (B) | Same summary and steps; generic tool descriptions instead of a subgraph | Image, reference, other studies |
| Guidance LLM → controller | Advice ending with the suggested-action line; discarded advice becomes empty | — |
| State → controller | State summary, admissible actions, non-reserved budget, advice | **The graph**, image, reference |
| State → verifier | Entries with support, quality flags | Image |
| Evidence → renderer | `present_*` and `indeterminate` entries (merged entries and sources); stateable negatives (R3w); `not_assessed` regions | Image, raw VLM text, `not_queried` concepts |
| Report + evidence → final checker | Both, plus `not_assessed` regions | Reference |
| Logs → aggregator (evolution) | Category counts by owner region / node / edge (§7.2) | All text, study IDs |

**Arms A and B** do not use the vocabulary or lexicon; their text is free. All evaluators score text vs text for every arm (§10).

**Support matching** [v0.7.1 §3.1]: a ZOOM/PROBE result with no matching entry creates nothing if the read is `absent`, if no ASSESS_REGION on the path asks the concept, or (PROBE) if the answers split. ZOOM matches entries whose side is the crop side, `n/a` or `bilateral`.

### 5.2 Failure handling (identical across arms where applicable)

| Failure | Handling | Logged as |
|---|---|---|
| Unparsable output (ASSESS_REGION) | One stricter retry with `<id>:strict` (counts as a call); then all concepts of the covered question sets `not_assessed`, and each covered region `not_assessed` unless already assessed | `parse_fail` |
| Unparsable output (other VLM nodes) | No retry; state unchanged | `parse_fail` |
| Invalid item in a parsed reply | Item dropped; the region is not marked | `parse_fail` ("item: …") |
| **Finding invalid only in zone or side** [DR-0010, 2026-11-20] | Kept, with the attribute set to `n/a` where the item's branch lists `n/a`; never mapped to a listed value. Where the region or crop fixes the side (lung reads, crops), a wrong side still drops the finding. OTHER loses an invalid side. Severity is never asked; code sets `n/a` and ignores a given severity | `attribute_coerced` (attributes named, never values) |
| Concept outside the region's schema | Lookup by ID, display name or synonym among the region's own concepts; else `OTHER` if it passes the OTHER checks; else dropped. A **yes/no** answer naming a concept outside the region's yes/no list is dropped, never OTHER | `concept_unmapped` |
| Refusal / empty | Empty raw output, or a structurally empty reply from a node covering a region with yes/no questions: as unparsable. A structurally empty reply from a region without yes/no questions is a valid "nothing found" | `refused` |
| Quality flag without a valid reason | Ignored | `quality_flag_without_reason` |
| Quality flag in `advisory` mode | Logged, not stored (§5.3) | `quality_flag_not_applied` |
| Inadmissible controller choice, or controller error | Treated as `proceed` | `invalid_choice` |
| Guidance call fails, or advice asserts findings | Controller runs with empty advice | `guidance_fail` / `advice_discarded` |
| Budget at the reserve | Optional action (advised or triggered) inadmissible | `budget_floor` (one per DECIDE visit or refused trigger) |
| Budget exhausted before the report | Code-rendered report from the evidence (same renderer), then checked as in F1 | `forced_template` (cause `budget`); `final_check_failed` if a check fails |
| A final-check code check fails | Report kept; failing checks recorded (§5.5) | `final_check_failed` (check names) |
| Executor error / timeout | Any exception in an attempt → rerun once from a **fresh state and budget** [V7-10]; then an empty report and no `study_normal`. A recovered study keeps its report and one `system_fail` record. Timeout is cooperative, checked between nodes. A logging failure aborts the run | `system_fail` |

- **Budget exhaustion cannot happen on a valid graph:** B5 bounds the worst case by the cap, so a zero `budget`-cause rate is expected by construction and does not mean the budget was ample. Budget pressure shows in `budget_floor`.
- **Analysis rule:** every test study is analysed in every arm; failure rates are reported (including recovered `system_fail`); a sensitivity analysis excludes studies failing in any arm.

### 5.3 Uncertainty and quality flags [DESIGN]

- **`indeterminate` arises from** [DR-0010]: the VLM answering "uncertain"; an unresolved conflict; a zoom or probe read that disagrees without independent backing; split probe answers (agreement below 80% of k); a quality flag on the region in `hedge` mode (present entries only); a `certainty_mismatch` downgrade; any resolution toward `absent` (R4). A classifier disagreement **alone** never hedges (§5.4 rule 3).
- **`present_probable`** arises only from the VLM answering "probable"/"likely"; code only carries it forward.
- **Expression:** the fixed lexicon; the renderer cannot invent hedges.
- **Quality flags** [DR-0010, 2026-11-20]. QUALITY_CHECK flags a coverage region only with a reason from the fixed list. The flags act in one of two modes, fixed per run and recorded in the run manifest:
  - **`hedge`** (the design as in v0.7): a flagged region's read gets the quality note, the verifier hedges its `present_*` entries, and no negative is written for its concepts;
  - **`advisory`**: flags are logged and not stored, so nothing acts on them; the four quality fields are still stored.

  The P0 runner and smoke runs use `advisory` by default (researcher decision, 2026-11-20), because on public images the PILOT VLM flagged regions it rated adequate and the flags hedged most of arm D's answers (DR-0010, DR-0020). **Which mode the experiment uses is open** (§20 #46), decided on PILOT before M3.
- **Evaluation caveat** [SRC + PROJ]: no validated hedging metric exists, and hedging conventions move label scores. S01 shows the best treatment of "uncertain" differs by finding; RadGraph's uncertain entity type has its lowest F1 (0.700 MIMIC; S03 Table 4). The gate's rule is fixed with a sensitivity analysis (§7.5, §11.6).
- **Limit:** confident errors yield no uncertainty signal (C-P13-05). Hedging sources compound (quality flags, quality notes, verifier rules, indeterminate zooms); a surge in `indeterminate` answers is traced to its source before any wording is tuned.

### 5.4 Evidence verification rules and variants [DESIGN; DR-0010]

**Conflicts the verifier handles** (detected by code, in this order: quality flags, group conflicts, support conflicts, side conflicts): `finding_vs_yes_no` (same call); `assertion_conflict` (present vs absent of one concept in one region across reads, **only where the side scopes overlap**: equal sides, or either side `n/a` or `bilateral` [V72-4 F-1, **not yet implemented**: B2.27]); `certainty_mismatch` (an unsided entry more certain than the sided entries of its concept, exactly one side recorded); `support_disagreement` and `classifier_disagreement`; `side_conflict`; `probe_split`.

- Present vs absent across *different* regions is not a conflict; R3w handles it.
- **Cross-region side inconsistency** [CC-3]: the same concept recorded one-sided by one region and bilateral by another is **not** a verifier conflict. It reaches the report and fails contradiction rule (b). Its P0 rate decides the resolution before M3 (§20 #43).

**Independent sources:** crop reads (ZOOM), probes, and the classifier above its threshold. Classifier support on an `indeterminate` entry is **neutral** [V7-12].

**Seed variant V1 ("independent support"):**
1. **Assertion conflict:** resolve toward the polarity independent support backs; all group entries take that assertion, so an `absent` entry can become `present_*`. If the backed side is `absent`, the non-absent entries become `indeterminate` (R4). Without backing, all become `indeterminate`.
2. **Side conflict:** if an independent source reports a different side and none agrees, set side `n/a` and flag (R7); never move the entry to the other side (all variants).
3. **Classifier–VLM disagreement without conflict:** flag only, unless a zoom agrees with the classifier. A lone disagreeing zoom gives `indeterminate` unless another independent source agrees with the entry.

| Variant | Conflict rule | Expected effect [HYP] |
|---|---|---|
| V1 | Resolve only with independent agreement; else `indeterminate` | Conservative; may over-hedge |
| V2 | Keep the original full-image reads unless ≥ 2 independent sources disagree; contradictory present/absent entries can coexist (the finding is written, the negative suppressed by R3w) | Fewer hedges; possibly more confident errors |
| V3 | Resolve toward the last crop read when one exists (a crop "absent" can only hedge); else V1 | Trusts zoom |

**Fixed in every variant:** never adds entries; never creates `absent`; probe splits hedge; quality flags hedge in `hedge` mode; the LLM review is advisory (`llm_flag`, changes nothing). Because the gate counts `indeterminate` as asserted (§7.5), a more hedging variant cannot lower gate false findings by hedging alone. The variant set V1–V3 is final (§20 #22). Whether the advisory review stays is open (§20 #47).

### 5.5 Coverage and consistency (`FINAL_CHECK`) [W-1, W-2; DR-0010]

One variant, **F1**, one pass, **no model call**:
1. **Code repairs:** a missing limitation sentence is added; a negative that is not stateable is removed and logged `unsupported_negative`.
2. **Code checks:**

| Check | Method |
|---|---|
| Region coverage | Every coverage region `assessed` or `not_assessed`; every `not_assessed` region has its limitation sentence. A region still `pending` is a coverage failure (should not occur on a valid graph) |
| Negative provenance (R3) | Every negative cites entries of exactly one concept, which is a stateable negative; text equals "No {display}." |
| Traceability | A finding sentence cites existing entries of one (concept, OTHER text) with ≤ 1 side and no `absent` entry, and its text **equals the lexicon rendering**, including the device and unsided-entry rules (§4.5). A limitation sentence names a `not_assessed` region and equals its sentence |
| Internal contradiction | Code rules over the cited entries: (a) a concept both stated and negated; (b) a (concept, OTHER text) written both one-sided and bilateral [CC-2]; (c) a negative for a concept with a present/indeterminate entry |
| Laterality/certainty | Cited entries have ≤ 1 side (devices: several sides in one device sentence) and none is `absent` |

3. **On a failing check:** the report is **kept**; the results are recorded as measured; `final_check_failed` names the failing checks (a repaired check counts as failed: a removed negative is recorded as `negative_provenance` false). Nothing regenerates and nothing is replaced.

**Consequence of code rendering** [CHECK C.2.1, C.2.5; W-1]: traceability, laterality and negative provenance can fail only through renderer or evidence bugs; contradiction rule (b) can fail when the evidence itself holds incompatible sides for one concept (CC-3). So the final check guards against bugs and **detects** one class of evidence inconsistency, which it cannot repair. Clinical consistency is set earlier, by the verifier and by R3w.

The **outcome** contradiction detector (§10.2) must differ from these rules [DECISION]; it is unvalidated, so the contradiction rate is descriptive (§10.3).

---

## 6. Run order and the static-graph procedure

### 6.1 Run order [R-1]

Pilots (all on PILOT/POOL; never TEST or CONFIRM) → **pre-registration of both RQs** → **TEST for arms A, B and D** (RQ2 answered) → evolution runs → CONFIRM → **TEST for F₁–F₃** (RQ1 answered, against the same D run).

Conditions:
- **R-1a:** RQ1 is pre-registered in full (K, margin m, VAL/DEV sizes, refiner prompt, executable library, gate rules) **before** any TEST run.
- **R-1b:** the computing setup is **frozen from the first TEST run to the last**: model revision, engine, batching, dtype, quantisation, image processor, image-size cap, GPU type and library versions, recorded in every run manifest. Any change requires re-running D on TEST under the new setup.
- **R-1c:** D's TEST run happens **once** and is reused for both RQs; no repeated runs to choose from.
- **D-2:** public non-MIMIC images are used only for setup, speed and format debugging and a first round of template fixes. Every pilot decision uses MIMIC PILOT/POOL. Runs on such images carry the `SMOKE` split label and are never measured as results [DR-0016].

### 6.2 Static-graph execution (arm D; each F_r at CONFIRM and TEST)

1. **Freeze and check.** Freeze the graph (validated, vocabulary hash required); record its SHA-256 in the registry; verify `vocabulary_sha256`. **A run refuses a non-frozen graph on CONFIRM and TEST** (the P0 runner refuses CONFIRM and TEST outright; the general check is B2.14).
2. Load pinned models and evaluators; verify the lockfile hash.
3. **Determinism check:** rerun 20 PILOT studies of an arm-D run with the same setup; compare per-study fingerprints (SHA-256 of the final report, the evidence record and the calls in logged order, excluding timestamps, latencies and token counts) [DR-0018]. If not identical, record the rate and switch the gate to re-evaluating the incumbent (§7.5). The seed has no PROBE for this reason.
4. Run `execute` on all studies of the split in manifest order (TEST: the seeded ordered list, §8.4), checkpointing every 50 studies.
5. Write the logs (§12.3) and a run manifest; export reports as report files keyed by study hash and labelled machine-generated [DR-0015].
6. Score only after the full run completes. TEST is scored once.
7. Compute realised calls (including failed attempts), tokens, call latency and wall-clock per study.

---
## 7. Self-evolution mechanism (arms F₁, F₂, F₃)

Nothing in §7 beyond the validator, registry lineage, graph diff and gate scoring is implemented at `c91b46b` [CODE].

### 7.1 Loop [DESIGN; adapted from PG Algorithm 1, §C7–C10]

```text
for run r in {1,2,3}:                          # different DEV/VAL draws; same TEST
  G* = seed; S*_val = score(G*, VAL_r)         # paired per-study vector, cached
  R = []                                       # rejection memory
  for round k in 1..K:                         # K fixed in advance (§20 #11)
     T = execute_all(G*, DEV_r)                # reused if G* unchanged since last round (cut 1)
     E = evaluate(T, gate_evaluator)
     Σ = aggregate(T, E)                       # §7.2
     Δ = refiner(G*, Σ, library, R)            # operation set, any size (§7.3)
     G' = apply(G*, Δ)                         # deletions, then updates, then additions
     if not guard(G', G*) or not validate(G') or not lint(G'):
          R.append((Δ, "guard/invariant/structural/lint", diagnostics)); continue
     S'_val = score(G', VAL_r)
     decision, stats = gate(S'_val, S*_val, cost(G'), cost(G*))   # §7.5
     log_round(...)
     if decision == accept: G* = G'; S*_val = S'_val
     else: R.append((Δ, "gate", stats))
  F_r = G*
  record Δ_VAL(F_r − seed on VAL_r); Δ_CONF(F_r − seed on CONFIRM)   # §11.4
```

### 7.2 Trace collection and aggregation [DESIGN]

Each gate-evaluator error on a DEV study is a disagreement on one CheXbert label (§7.5), mapped to concepts and nodes through the vocabulary's **inverse map** (label → concept IDs):
- **False finding** (generated asserted, reference not): attributed to the `source_node`s of the entries whose concept maps to the label. A **merged entry is attributed through `derived_from`**, never its own `region`. If the asserting sentence came from `OTHER` or cannot be traced, the error is `untraced`.
- **Missed finding** (reference asserted, generated not): attributed to the **owner region(s)** of the mapped concepts (D10). Labels mapped from concepts with different owners count once under each owner and are flagged `multi_owner`.

The aggregator (code only) outputs Σ:

| Statistic | Granularity |
|---|---|
| Error counts and per-study rates | category × owner region × CheXbert label |
| Optional-check usage | per edge: admissible / chosen / triggered / refused at the reserve |
| Guidance usage | per decision node: guidance calls, suggested-action distribution, adherence, discarded advice |
| Check help/harm | per optional node |
| Conflict and resolution counts | per conflict type and verifier variant, **handled conflicts only**; advisory types (`llm_flag`, `unsided_written_separately`) reported apart |
| Region coverage (`not_assessed` rate) | per region and concept |
| `OTHER` rate, unmapped-concept rate, unsupported-negative removals | per region |
| `final_check_failed` by check | per graph |
| Parse failures, coerced attributes, forced templates, budget-floor hits | per node |
| Realised calls and tokens | per node |

**Withheld:** report and reference text, study IDs, image content, per-study examples, `OTHER` free text. Finding names appear only as concept IDs.

**Optional [DECISION #12]:** probe-based attribution (§10.5) on 100 sampled DEV errors per round.

### 7.3 Candidate edits: PG-style operations over a fixed executable library [V72-1 to V72-5]

**Operation set.** Each round the refiner returns:

```json
{"operations": [
  {"op": "delete_edge", "source": "...", "target": "...", "relation": "..."},
  {"op": "delete_node", "id": "..."},
  {"op": "add_node", "node": { "...full node object, §3.1..." }},
  {"op": "update_node", "id": "...", "fields": { "..." }},
  {"op": "add_edge", "edge": { "...full edge object..." }},
  {"op": "update_edge", "source": "...", "target": "...", "relation": "...",
   "fields": {"condition": "...", "guidance": "...", "pitfalls": "..."}}
 ],
 "rationale": "..."}
```

- Applied in the order deletions → updates → additions (PG §C10.1 applies deletions first).
- **Any number of operations per round** (no cap). The whole set is guarded, validated and gated together. The rationale is logged and never used by the gate.

**The executable library** (what operations may use):

| Element | Allowed values |
|---|---|
| Node types | The §3.2 library (PROBE only after V7-15) |
| ASSESS_REGION | `covers` and `input` such that `assess_region:<covers>[:crop_<side>]` is in the manifest (B7); `max_calls` = 2 |
| ZOOM / PROBE | Active concepts with a `zoom:` / `probe:` template; hemithorax crop; k ∈ {3, 5} |
| SECOND_READ | Target concepts as B9 allows |
| Variants | Verifier V1–V3; final check F1 only |
| Relations | `NEXT`, `TRIGGERS`, `OPTION` with the B1 rules |
| Conditions | Any expression in the condition grammar [V72-2] |
| Edge text | Free text passing the linter [V72-3] |

This mirrors PG's rule that action nodes must match an available tool; here it is **enforced** by the validator (B1, B7, B9).

**Node IDs.** A node kept from the parent keeps its ID (PG Rule 6), so traces, attribution and leave-one-out stay comparable; new nodes get new IDs; `update_node` cannot change `id` or `type`.

**Never editable** (enforced by the never-editable guard, B2.18, which compares a candidate's fixed fields with its parent's and rejects any operation touching them): prompt template text and the manifests; models and decoding (incl. PROBE temperature); the coverage list and region scopes; GENERATE_REPORT's input and the renderer's section order; the call cap and ASSESS_REGION `max_calls`; the relation set and the condition grammar; the vocabulary, concept statuses, question sets, pertinent negatives, lexicons, limitation sentences, owner regions, the classifier table and all evaluator mappings (D15).

**Side handling required before M7** [V72-4]: F-1 side-aware `assertion_conflict` (§5.4), F-2 crop-aware bilateral merge (R6), F-3 invariant I1b (§3.4), F-4 an equivalence test: for the same perception, the split-pleura graph and the seed give the **same report** in the bilateral, one-sided and normal cases (the unsided full-image case differs by construction and is documented). The seed reads every region on the full image, so F-1 and F-2 should not change seed behaviour [INF; Appendix C]. A split graph's worst case is higher, so it can be accepted only if the cap allows it (B5, gate criterion 3).

**Analysis categories** [V72-1]. Accepted operation sets are classified post hoc from the graph diff into E1–E12 plus **"other structural"**, for evolution history (§11.6 item 4) and leave-one-out; never for acceptance:

| Code | Category |
|---|---|
| E1 | Optional node (ZOOM, SECOND_READ, PROBE) added or removed |
| E2 | Edge condition changed |
| E3 | Optional check converted between advised and triggered |
| E4 | ASSESS_REGION nodes reordered |
| E5 | Guidance or pitfall text changed |
| E6 | Optional-node parameter changed (crop, k, target concept) |
| E7 | Verifier variant switched |
| E8 | Final-check variant switched (**empty**: F1 only [W-1]) |
| E9 | ASSESS_REGION nodes merged |
| E10 | A region split into side-crop nodes |
| E11 | QUALITY_CHECK removed or restored |
| E12 | ASSESS_REGION input changed between full image and a hemithorax crop |
| other | Any other structural change (e.g. a DECIDE node added or removed, an edge rewired) |

**Refiner prompt** (§20 #45): adapted from PG's refiner prompt (App. B.5, pp. 22–23): the output schema above, the executable library in full, the rejection memory, the aggregated statistics. Written on PILOT/DEV dry runs before M7.

**Fallback before pre-registration only** [V72-5]: if the M7 dry run shows mostly invalid or broken operation sets, the researchers may restrict the operation set (e.g. back to typed edits) or cap edit-set size, with the reason recorded (§15). Never after pre-registration.

### 7.4 Structural validation and content linting

- **Validation:** §3.4. **Never-editable guard:** §7.3.
- **Edge text** is free [V72-3]; the linter's blocked lists carry all edge-text control:
  - presence or prevalence assertions (phrase list);
  - co-occurrence rules between findings (two active concepts in one sentence with a connector);
  - numeric priors (any number outside identifiers);
  - 8-token n-gram overlap with DEV reports (runs only when DEV texts are supplied);
  - study-ID patterns (an ID word + a number; ≥ 6 digits; ≥ 8 mixed hex characters);
  - finding terms that are not active display names or synonyms. Today only terms of listed non-active concepts are blocked; **the M7 linter must also block finding terms outside the vocabulary**; the term list comes from PILOT + POOL references (RadGraph run of §8.3) or that plus a published lexicon, chosen at M7 and frozen with the linter [V7-8].
- **Audit:** the researchers review the edge text of every accepted graph, and the review is recorded (control C8). The reviewer app renders every edge's full text; recording the review is not implemented.

### 7.5 Strict acceptance gate

**Gate evaluator scoring (D5–D7)** [DR-0015]. CheXbert labels the generated and the reference Findings text (S02 §3.1: 13 labels ∈ {blank, positive, negative, uncertain}; No Finding ∈ {blank, positive}). Per study and per **gate label**:
- **Gate labels (12):** Enlarged Cardiomediastinum, Cardiomegaly, Lung Opacity, Lung Lesion, Edema, Consolidation, Atelectasis, Pneumothorax, Pleural Effusion, Pleural Other, Fracture, Support Devices. **Excluded:** No Finding (derived; weakest head, F1 0.640, S02 Table 2) and Pneumonia (not assessed, D7).
- **Primary rule (D6):** asserted = positive **or uncertain**; not asserted = negative or blank. False finding = generated asserted & reference not; missed finding = the reverse. Treating uncertain as asserted prevents gains from hedging.
- **Sensitivity rule:** uncertain = not asserted (CONFIRM/TEST only; never for gate decisions).
- **Family sensitivity (D8):** Lung Opacity, Consolidation, Atelectasis, Edema, Lung Lesion collapsed to one "parenchymal" label, asserted if any member is (CONFIRM/TEST only).

The gate compares candidate and incumbent on VAL_r study by study: d_i = errors_i(candidate) − errors_i(incumbent), errors = false + missed findings under the primary rule. The **whole operation set** is accepted **only if all** hold:
1. **Improvement beyond noise:** the one-sided 95% paired-bootstrap upper bound of mean(d) is below −m; m ≥ 0 is set in P2 so that the null-edit false-accept rate is ≤ 5% [DECISION: target rate].
2. **No guard category worsens:** for each guard category, the 90% lower bound of the mean increase is ≤ 0 **and** the point increase ≤ τ_c [DECISION]. Guard categories: false finding; missed finding; internal contradiction (reference-free outcome detector, unvalidated, §10.3); `not_assessed` rate. Location/laterality and severity cannot be guarded (CheXbert does not measure them); they are monitored on CONFIRM and TEST with GREEN (§16).
3. **Cost:** mean realised calls ≤ cap, and the parse-failure rise ≤ a pre-set amount.
4. **Ties are rejected.**

Criterion 2 guards against hitchhiking within the guard categories; leave-one-out (§11.6) examines the rest. If the determinism check passes, cached incumbent outputs are reused; otherwise the incumbent is re-run with each candidate.

**Compute cut 2** (§12.2; §20 #49): screening candidates on ~100 VAL studies before the full VAL would change the gate's statistics. If adopted, it is decided before P2, and P2 calibrates the gate exactly as it will run.

**Note [INF].** The gate scores code-rendered D/F text whose phrases have known labels (round-trip test), so labeler error on the generated side is close to zero; gate differences between graphs reflect the evidence and which sentences are stated. Edits that change wording for the same evidence remain possible (e.g. merges or splits that change how sides are grouped); F-2 removes the known case, and leave-one-out and the lexicon-swap analysis bound the rest.

### 7.6 Rejected edits, stopping, returned graph, confirmation

- **Rejection memory:** rejected sets and reasons go back to the refiner (PG §C10.3). An identical re-proposal of a whole set is rejected without validation; a new set containing some rejected operations is allowed.
- **Stopping:** fixed K rounds, no early stopping (PG §C7).
- **Returned graph:** the incumbent after round K, never selected on TEST (PG §F7).
- **CONFIRM** [DECISION #13; recommended diagnostic only]: Δ_CONF is computed once per run as an overfitting diagnostic; it does **not** decide whether the graph goes to TEST. Its size may be cut (§12.2, cut 4).

---

## 8. Data [D-1; DR-0014]

### 8.1 Primary dataset: MIMIC-CXR

- **Images and metadata:** MIMIC-CXR-JPG 2.1.0; **reports:** MIMIC-CXR 2.1.0 (PhysioNet, credentialed access under each researcher's own approval and data use agreement; §13).
- **Why** [D-1, researcher decision 2026-11-04]: replaces IU X-Ray as the primary dataset. v0.7's IU-specific unknowns (patient identifiers, licence, age filter) no longer apply.
- **Evaluator fit:** the published validation of all three evaluators used human-written MIMIC-CXR reports (§10.3; P04 used Impression sections only), so our references are closer to their validation setting than IU X-Ray was. CheXbert's published test set is 687 MIMIC-CXR **test** reports (S02 Table 1) [SRC]. Whether evaluator training data or the VLM's and classifier's training data overlap the official test split is **[UNKNOWN]** and must be checked against each source (§20 #51; §16).
- **Public non-MIMIC images** (e.g. NIH ChestX-ray): setup and debugging only (D-2, §6.1).

### 8.2 Inclusion and exclusion [DESIGN; DR-0014]

Each step is one row of the inclusion flow table, counts reported:

| Step | Removed |
|---|---|
| `no_frontal_image` | No image with `ViewPosition` exactly PA or AP |
| `no_official_split`, `not_in_study_list`, `report_missing` | Study missing from a required file |
| `no_findings_section` | No Findings header |
| `combined_findings_header` | Findings only under a combined header (e.g. FINDINGS AND IMPRESSION), excluded because the reference would include the impression (researcher decision 2026-11-04) |
| `findings_only_placeholders` | Only de-identification tokens |
| `findings_too_short` | Fewer than 3 words (placeholders do not count) |
| `no_strata_label` | No stratum label for the study |
| `subject_also_in_official_test` | A train/validate study of a subject who is also in the official test split (removed so nothing leaks into TEST) |
| `extra_study_*_patient` | TEST, PILOT and CONFIRM keep one study per patient (seeded choice) |

- **One frontal image per study:** PA first, then AP, then the lowest `dicom_id` (`DRAFT(spec§8.2)`).
- **Adults only, English:** no filter is applied, because the files have no age or language field; stated as an assumption to verify (single adult academic hospital; English reports).

### 8.3 Preprocessing [DESIGN; DR-0014, DR-0016]

- **Images:** MIMIC-CXR-JPG files as distributed; no enhancement. Resizing is done by the VLM's pinned image processor (recorded in the manifest); crops are cut at the original resolution.
- **Text:** the first Findings section, from its header to the next header; whitespace normalised; a run of three or more underscores becomes one `___`; references are never otherwise rewritten (header lists `DRAFT(spec§8.3)`).
- **Study IDs:** keyed HMAC-SHA256 of the study ID with a secret key kept outside the repository, at data loading [DR-0014]. Logs reject unhashed IDs; images are known only by the SHA-256 of their file.
- **Strata (D11):** abnormal if any of the 12 pathology labels (the 13 non-No-Finding labels minus Support Devices; Pneumonia included because only references are labelled) is positive **or uncertain** on the reference; otherwise normal. Labels come from CheXbert on references; until CheXbert runs, from the MIMIC-CXR-JPG CheXpert label file (`DRAFT(spec§8.3)`).
- **Vocabulary frequency audit (D9):** RadGraph (or CheXbert plus a term count) on **PILOT + POOL** references only, never CONFIRM or TEST; it ranks candidate concepts and can supply the linter's term list (V7-8).
- **Orientation:** manually check 50 random PILOT images at M0.

### 8.4 Splits [DESIGN; DR-0014]

By patient. Every seeded choice orders by a SHA-256 of (seed, purpose, ID), so splits depend only on the seed and the IDs.

| Split | Size | Source | Use | Touched |
|---|---|---|---|---|
| PILOT | 150 | official train + validate; one study per patient; stratified | Pilots, template development, lexicon round trips (both), vocabulary audit | Repeatedly |
| TEST | Power-based (§11.5); planning 350–500 | **official test split** only; one study per patient; a seeded ordered list whose every prefix is within one study of each stratum's share, so TEST is its first n | All arms | Once, after pre-registration |
| CONFIRM | 200 (may be cut, §12.2 cut 4) | official train + validate; one study per patient; stratified | Δ_CONF per run | Once per run |
| POOL | Remainder (all eligible studies of the remaining patients) | official train + validate | DEV_r (≈ 600; may be cut to ≈ 300, cut 3) and VAL_r (≈ 400), drawn disjointly per run with seed r; references also used once for the vocabulary audit | Within run r |

- VAL size takes priority over DEV size [DECISION].
- Too few patients is an error; sizes are never silently reduced.
- Manifests are hashed before any experiment; outputs live outside the repository and are never overwritten.

---

## 9. Experimental conditions

### 9.1 Core arms (RQ v0.5 §8.1)

| Arm | Description | Role | Status at `c91b46b` |
|---|---|---|---|
| **A** Single pass | VLM writes findings from the full image in one call (free text; template `arm_a_findings_v1`) | Descriptive anchor | Implemented [DR-0016] |
| **B** No-graph agent | Same VLM, guidance LLM, controller, tools, shared templates and call cap. VLM draft → loop of decision steps → revise. Generic advice from tool descriptions. No coverage invariants, evidence record, verifier or canonical vocabulary (free text) | RQ2 comparison; "extra advice call without a graph" control | Template IDs provisional; not built (M4) |
| **D** Frozen seed graph | §3–6, with the frozen vocabulary and lexicon | RQ2 intervention; RQ1 comparison | Implemented as a draft |
| **F₁, F₂, F₃** Evolved graphs | §7, same frozen vocabulary and lexicon | RQ1 intervention | Not built (M7) |

Optional: Appendix A (hand-revised graph) and RQ v0.5 §8.3.

### 9.2 Held constant

Identical across arms where they apply: VLM version, revision, dtype and quantisation; text LLM; image processor; classifier, label table and thresholds; crop geometry; shared prompt templates (one manifest); decoding (temperature 0, greedy, except PROBE, whose temperature and per-study seed are fixed [V7-15]); quality-flag mode (§5.3); call cap; evaluator versions; TEST studies; **the frozen vocabulary, lexicon and renderer across D and F₁₋₃**; and, from the first TEST run to the last, the whole computing setup (R-1b).

### 9.3 Budget matching (C1)

1. B's cap = D's mean realised calls on PILOT, counting guidance and controller calls and calls of failed attempts; realised guidance calls per arm are reported separately.
2. Realised calls are reported per arm. If B and D differ by > 10% on TEST, run a matched-subset sensitivity analysis (studies within ± 1 call).
3. Evolved graphs stay under the cap by gate criterion 3 and B5.

### 9.4 Prompt-effort parity (C3)

Prompt development for B and D uses PILOT only. Time per arm is logged; target ≤ 20% difference [DECISION]. Vocabulary, lexicon (both) and template authoring time count as D-side effort. Templates are frozen at M3, before any experiment.

---
## 10. Evaluation measures

All evaluators score **generated Findings text vs reference Findings text**, for every arm; none reads the evidence record. Implementation [DR-0015]: CheXbert gate scoring, GREEN counts and RadGraph F1 scoring are built; **RadGraph inference is not built**; the real checkpoints are pinned by SHA-256 and not yet verified on real data.

### 10.1 Primary outcome

**Clinically significant errors per study** on TEST, compared as paired per-study differences, using **GREEN significant-error counts** (the sum of the used categories, never the GREEN ratio). Fixed in advance on published evidence (§10.3). Test evaluator only, never used inside the gate.

| Strength | Limitation |
|---|---|
| Category counts suitable for paired tests; open model runs locally | Weakest on hallucination and omission (C-P07-09); validated on human-written reports, not VLM findings; no laterality category; LLM-judge dependence; teacher-prompt wording conflicts with categories (a)/(b) [PROJ: P07 analysis, A.1 p. 385]; normal statements counted as matched findings [PROJ: P07 analysis, A.2 p. 386], so the **count** is used |

- **Comparison categories (e)/(f)** stay excluded (vocabulary `evaluator_mappings.green`). The v0.7 reason ("IU X-Ray has no prior studies") **no longer applies**: MIMIC-CXR references can refer to prior studies, while no arm sees a prior. The reason is to be restated [DECISION, §20 #50].
- **Unparsed GREEN outputs** are missing, never zero; the primary analysis uses **complete-case** studies (parsed in every arm compared); a PILOT unparsed rate above 5% must be fixed before pre-registration [E; DR-0015].

### 10.2 Secondary measures

Process measures are computed per (run, arm, graph) group [DR-0011]. Scripted runs are marked SIMULATED and SMOKE runs are refused unless asked for; neither is a result.

| Measure | Type | Use | Limitation / definition |
|---|---|---|---|
| Errors by category (GREEN) | Reference-based | H1 #4; H2 mechanisms | Weak per-category validity |
| CheXbert 12-label asserted-disagreement count (§7.5) | Reference-based | **Gate evaluator**; robustness check on TEST | Coarse; no side/severity; no published radiologist alignment |
| RadGraph F1 (P04: exact token + entity label; mean of entity F1 and relation F1, P04 p. 9) | Reference-based | **Secondary**; robustness check | Lexical; 0 for empty sets, as P04 (researcher decision; DR-0015) |
| Internal contradiction rate | Reference-free | Safety secondary; gate guard | Detector not validated; must differ from the in-pipeline rules; not built |
| Laterality-error indicator | Reference-based | H2 mechanism | Side extraction unvalidated; not built |
| Region coverage | Process | Procedure ran as intended | (study, region) pairs `assessed` or `not_assessed` / all pairs |
| Evidence traceability | Process | Same | Structural and verified variants over final-report sentences |
| `not_assessed` rate; limitation-sentence rate | Process | Honesty of coverage; gate guard | Per region |
| `OTHER` rate; unmapped-concept rate; OTHER naming an active concept | Process | Output outside the vocabulary | Arms D/F |
| `unsupported_negative` count | Process | Renderer bug signal (expected 0) | Arms D/F |
| Unanswered pertinent negatives | Process | Hollow-coverage signal; R-D5 input | Per region and study |
| `attribute_coerced`, `quality_flag_without_reason`, `quality_flag_not_applied` | Process | Format slips kept; quality-flag behaviour | Per node |
| Advisory flags: `llm_flag`, `unsided_written_separately`; `certainty_mismatch` | Process | Verifier review and join-rule activity | Not correctness |
| `forced_template` (cause `budget`, 0 by construction); `final_check_failed` by check; `budget_floor`; `system_fail` incl. recovered | Process | Pipeline health; budget pressure | Per group, node, decision node and trigger |
| Cross-region side inconsistency [CC-3] | Process | P0 input to §20 #43 | Studies with ≥ 1 (concept, OTHER text) whose present/indeterminate entries from different regions include `bilateral` and a one-sided entry; per concept |
| Guidance-call rate | Process | Whether arm D exercises guidance (§16) | Per arm and decision node |
| Check help/harm ratio; advice help/harm | Process | Value of optional checks and advice | Uses reference; observational |
| Advice adherence; discarded-advice rate | Process | — | chosen = suggested / decisions with a suggestion |
| Validation-to-test transfer (§11.4); regression rate | Methodological | H1 #2 | Δ_VAL selection-biased |
| Evolution history | Descriptive | Accepted/rejected sets, operation counts, §7.3 categories incl. "other structural" | — |
| Gate false-accept rate | Methodological | RQ1 testability | Pilot only |
| Calls, tokens, call latency, wall-clock, GPU-s | Cost | Every contrast | Per study and node |
| Report length (C10); `study_normal` distribution | Descriptive | Interprets negative-statement effects | — |
| Human-audited error rate (optional, §10.4) | Human | Corroboration | Small n |

BLEU/ROUGE/METEOR/BERTScore appear in the appendix only. RadCliQ (P04 p. 5, Table 4) is not adopted.

### 10.3 Evaluator justification from published evidence

**Researcher decision (2026-10-15):** evaluators are justified by published evidence; there is no evaluator-validation pilot. The lexicon round trip (§4.5) and the lexicon-swap analysis (§11.6) test our own phrases, not the evaluators.

| Role | Evaluator, source [E] | Published evidence | Known limitation |
|---|---|---|---|
| **Primary test outcome** | GREEN-RadLlama2-7b (Hugging Face `StanfordAIMI/GREEN-RadLlama2-7b`; Llama 2 licence), significant-error counts | Kendall τ = 0.63 (95% CI 0.56–0.69) with radiologist error counts on ReXVal; inter-expert τ = 0.81 (P07 Table 6) ⚠ | Per-category accuracy weakest for false findings and omissions (0.34 / 0.38; P07 Table 4) ⚠; no laterality category |
| **Gate evaluator** | CheXbert (`chexbert.pth`, Hugging Face `StanfordAIMI/RRG_scorers`, MIT as recorded) with local `bert-base-uncased`; reimplemented from CheXbert's code | **Labeling accuracy only** [SRC]: weighted-F1 0.798 (95% CI 0.775–0.816) vs CheXpert labeler 0.743 and a radiologist benchmark 0.805 on 687 MIMIC-CXR test reports (S02 Table 1, p. 1504). **No published radiologist-alignment figure for label-disagreement counts** (τ = 0.499 belongs to CheXbert vector similarity: P04 pp. 3, 8) | Blind to location, side, severity and unlisted findings (S02 §3.1); 512-token limit; trained mainly on Impression-derived labels (S02 §3.2); weakest classes Pleural Other 0.534, No Finding 0.640, Lung Lesion 0.664 (S02 Table 2) |
| **Secondary / robustness** | RadGraph 1.0.0 (PhysioNet, Credentialed Health Data License 1.5.0; local only), RadGraph F1 | τ = 0.515 (95% CI 0.449–0.578) total errors; 0.531 (0.465–0.584) significant errors, on 50 ReXVal studies (P04 p. 3) [SRC] | Exact-token matching; RE micro-F1 0.82 MIMIC / 0.73 CheXpert (S03 Table 5); uncertain entity weakest (S03 Table 4) |

Gate evaluator ≠ test evaluator (control C6).

**Gaps the published evidence does not cover** (§16):
1. Validation was on human-written MIMIC-CXR reports (P04 on **Impression** sections only, p. 8), not on VLM-generated or template-rendered **Findings**.
2. Whether they detect the errors the graph targets (omissions, side errors) on our outputs is not established; **a null result could reflect evaluator insensitivity**.
3. The gate's error count has no published alignment with radiologist error counts.
4. No published validation of the contradiction detector.
5. Behaviour on our fixed phrases is known only through the round-trip test.
6. **[UNKNOWN]** whether any evaluator's training data overlaps the MIMIC-CXR official test split (§20 #51).

⚠ GREEN τ values and table locations still to be checked against the P07 PDF.

### 10.4 Human audit on TEST (optional)

If a radiologist becomes available: a stratified random subset (e.g. 50–100 studies × arms B, D and pooled F), graded blind to arm against the images; corroboration only. Without it, claims refer to "automated clinical evaluators with published radiologist agreement (GREEN, RadGraph F1) and a validated report labeler (CheXbert)". Any audit of MIMIC images follows §13.

### 10.5 Probe-based error attribution [PROJ: Version A reassessment v0.1 §2.4]

| Category | Rule |
|---|---|
| Procedural | Correct ≥ 4/5 |
| Perception | Wrong ≥ 4/5 |
| Uncertain | Split answers, or hedged reference |
| Indeterminate | No probe possible |

Probe questions use the targeted concept's ID; the display name comes from the template. Used in P1 and in error analysis; it measures headroom, not causation. The in-pipeline PROBE uses the same threshold (≥ 80% of k, k the denominator even when answers fail to parse). Sampling is seeded per study before P1 [V7-15]. The attribution procedure itself is not built.

---

## 11. Statistical analysis and error analysis

None of §11 is implemented at `c91b46b`.

### 11.1 Pre-specified comparisons [PROJ: RQ v0.5 §7.4]

| Question | Contrast | α | Primary statistic |
|---|---|---|---|
| RQ2 | D − B | 0.05, two-sided | Mean paired difference in significant errors/study; 95% percentile bootstrap CI (10,000 resamples over studies), complete-case for GREEN |
| RQ1 | F̄ − D, F̄_i = mean over r of errors_i(F_r) | 0.05, two-sided | Same |

- Wilcoxon signed-rank as a robustness check.
- **Cross-evaluator robustness rule** [DECISION; recommended]: "improvement" means fewer CheXbert asserted disagreements and **higher** RadGraph F1; a significant primary result is **robust** only if both point the same way as GREEN; otherwise **evaluator-dependent**; no additional tests. If RadGraph F1 is unavailable (§15), CheXbert only, stated.
- No hierarchical gating and no correction across the two questions (issue I6), stated in the pre-registration.
- Arm A results are descriptive; all secondary outcomes are exploratory, with CIs.

### 11.2 Per-run stability (issue I2)

For each run r, mean(F_r − D) on TEST with its 95% CI; run r **improves** if the point estimate is < 0. The H1 stability criterion holds if ≥ 2 of 3 runs improve.

### 11.3 Trade-off test (issue I3)

For each GREEN category c ∈ {false finding, missed finding, location/laterality, severity} ((a)–(d)): paired bootstrap of the mean increase, two-sided p-values, Holm-adjusted across the four. An adjusted significant **increase** alongside a primary improvement is a trade-off, not support.

### 11.4 Validation-to-test transfer (issue I4)

| Quantity | Definition | Note |
|---|---|---|
| Δ_VAL | mean(F_r − seed) on VAL_r | Biased toward improvement by selection |
| Δ_CONF | Same on CONFIRM | Unbiased, small n |
| Δ_TEST | Same on TEST | Primary per-run estimate |
| Transfer ratio | Δ_TEST / Δ_VAL (when Δ_VAL < 0) | With bootstrap CI |

**H1 contradiction #2** is met if Δ_VAL < 0 while the CI of Δ_TEST includes 0 or lies above it, in ≥ 2 of 3 runs [DECISION to approve].

### 11.5 Sample size

n ≈ ((z₁₋α/₂ + z₁₋β)·σ_d/δ)², σ_d from P0, δ fixed in advance [PROJ: RQ v0.5 §7.3]. Illustration: σ_d = 1.0, δ = 0.15 → n ≈ 350. Use the larger σ_d of the two contrasts. TEST size comes from σ_d, never from budget.

### 11.6 Error analysis (exploratory)

1. Category profile per arm; normal vs abnormal strata (C5); report length (C10).
2. Node-level and owner-region attribution for errors in D and F.
3. Optional-check help/harm per check type, including how often each check changes an entry (V7-17).
3a. **Guidance analysis:** guidance-call rate and adherence per arm and decision node; errors after followed vs not-followed advice; graph-derived (D) vs generic (B) advice, incl. 20 sampled advice texts per arm.
4. **Evolution history:** per accepted set: operation counts, §7.3 categories (incl. "other structural"), category deltas on VAL; cumulative structural diff seed → F_r; rejection counts by reason.
5. **Leave-one-out attribution:** per run, revert one accepted set at a time and score on VAL_r (§20 #23).
6. Probe attribution of a random sample of D's TEST errors, to interpret a null RQ1.
7. Leakage audit rate for accepted edges.
8. **Hollow-coverage check:** missed-finding rates for merged regions, D vs F_r on TEST.
9. Ten randomly sampled studies where D and F differ, with traces (presented under §13 rules).
10. **Vocabulary and output-form diagnostics:** CheXbert under the sensitivity rule and the parenchymal-family collapse; `OTHER`, OTHER-naming-an-active-concept, unmapped-concept, `not_assessed` and limitation rates per arm/region; TEST errors on Pneumonia (reference-only label) reported separately; lexical-advantage check (GREEN vs RadGraph F1 agreement in D/F vs A/B); **lexicon-swap sensitivity** [V7-11]: D's and each F_r's TEST reports re-rendered from the logged evidence with the second lexicon through the same renderer (only wording changes); both renderings scored with GREEN, CheXbert and RadGraph F1; reported per evaluator: the lexicon effect within D with CI, and D − B and F̄ − D under each lexicon; a contrast whose sign differs between lexicons, or whose CI excludes 0 under one only, is **phrasing-dependent**. No α spent; evaluator runs only.
11. **Pipeline diagnostics:** `forced_template`, `final_check_failed` by check, `budget_floor` per decision node and trigger, `system_fail` (incl. recovered), coerced attributes, quality-flag codes, advisory-flag rates, all per arm.
12. **Perception check first** (every pilot and TEST result): present and indeterminate rates per concept against references, for over-calling and misses; a procedure cannot fix what the VLM cannot see.

---

## 12. Compute, software, logging and reproducibility

### 12.1 Models [all local, none retrained]

| Role | Choice | Status and checks |
|---|---|---|
| VLM | **MedGemma-4B** (`google/medgemma-4b-it`, pinned revision; Health AI Developer Foundations terms) for PILOT; Qwen2.5-VL-7B-Instruct kept as the alternative [DR-0016, 2026-11-20] | Chosen after public-image smoke runs, where with advisory quality flags its region reads over-called less than Qwen2.5-VL-7B's; it still called an enlarged cardiomediastinum on every image (DR-0016). Whether it stays for the experiment: §20 #4. bfloat16 where the GPU has it, float32 otherwise (Gemma 3 overflows in float16). MIMIC-CXR may be in its training data; not an exclusion criterion, a stated limitation [V]; overlap with the official test split [UNKNOWN] |
| Guidance LLM / controller / verifier review / refiner | The VLM's language model in text mode, one model for all text roles (mirrors PG §D3) [DR-0016; §20 #5] | Roles are separate interfaces; the manifest records each |
| Classifier | TorchXRayVision 1.5.7, weights `densenet121-res224-all` (Apache-2.0), file SHA-256-checked before loading [S-1; DR-0019] | 10 of 11 active concepts covered (not SUPPORT_DEVICE); thresholds 0.5 `DRAFT(spec§20#39)` until PILOT. Trained on data including MIMIC-CXR and Open-i (stated limitation). Weights' terms of use to record |
| Evaluators | §10.3 [E; DR-0015] | Separate environment from the models (incompatible pins); checkpoints hash-pinned; offline loading |

### 12.2 Compute

**Measured, not estimated** [PROJ: compute reduction options v0.1]: on the first smoke test (Qwen2.5-VL-7B, 2 × T4, float16, unbatched) about 14 s per call and about 15 calls per study for arm D, i.e. about 3.5 min per study. At that speed the full design (about 17,000 study-runs) needs roughly 1,000 GPU-hours on T4s. These figures are replaced by P0 measurements on the lab GPU and the chosen VLM.

| Part | Study-runs | Share |
|---|---|---|
| Evolution: 3 runs × K = 4 × (DEV 600 + VAL 400) | ≤ 12,000 | ~70% |
| TEST: 6 arms × 350–500 | 2,100–3,000 | ~15% |
| Pilots | ~1,500 | ~9% |
| CONFIRM: 4 graphs × 200 | ~800 | ~5% |

**Compute cuts** (§20 #49):

| # | Cut | When decided | Effect |
|---|---|---|---|
| 1 | Reuse DEV runs when the incumbent is unchanged | Build at M7; requires the P0 determinism check to pass | None if deterministic |
| 2 | Screen candidates on ~100 VAL studies; full VAL only for the rest | **Before P2** (P2 must calibrate the gate as it will run) | Changes the gate's statistics; a recorded design change |
| 3 | Smaller DEV (≈ 300) | After P0 and P2, before M8 | Noisier refiner statistics |
| 4 | Smaller or no CONFIRM | After P0 and P2, before M8 | Loses an overfitting check, not a result |

Together about 5,000–7,000 study-runs. **Not recommended:** K = 3 (fallback only), smaller VAL, two evolution runs (breaks H1's stability criterion), smaller TEST for budget reasons. **Speed levers,** in order: batching and a faster GPU first; then capped image size, shorter prompts and outputs (incl. prefix caching), quantisation (8-bit before 4-bit) only if needed. Every setting that can change outputs is fixed before P0 and kept for every run, and recorded in the manifest (R-1b).

### 12.3 Software and logging [DR-0011, DR-0013, DR-0016, DR-0018]

- **Stack:** Python 3.11, uv lockfile; pydantic; PyYAML; JSONL logs; Git for code, graph registry and vocabulary. Model and evaluator packages are optional extras in **two separate environments** (`models`: torch, transformers, accelerate, Pillow, torchvision, torchxrayvision; `evaluators`: torch, transformers, GREEN's package), imported only inside their loaders. Path checks use an own DFS. Reviewer app: FastAPI and a React/TypeScript frontend. Statistics packages are not yet declared.
- **Vocabulary tooling:** loader validates the file, generates per-region question sets and JSON schemas, and computes the hash (SHA-256 of the raw bytes).
- **Run manifest:** run_id, arm, split, graph_id and SHA-256, vocabulary SHA-256, node types, configuration (backend kind; each role's model, revision, dtype, quantisation, token cap, device map; the image processor; the classifier's pinned weights; template set ID and hash; `max_calls`; quality-flag mode; data manifest name and SHA-256; report section order), the run environment (Python and package versions, CUDA and driver, GPUs), code version, start and end times. SIMULATED and SMOKE runs are marked.
- **Per-call log:** run_id, arm, split, graph_id/hash, vocabulary hash, study_hash, node_id, step, attempt, call_id; template id and rendered-template SHA-256; input hash; model id/revision/quantisation, decoding (temperature, seed, token cap used); raw output (untruncated), parsed output, status; tokens in/out, latency, GPU-seconds.
- **Per-decision log:** decision node, step, attempt, admissible set, guidance input hash, advice text, suggested action, chosen action, adherence flag, discarded flag, the controller's raw reply.
- **Per-step log:** study start (initial state), each node (state delta, calls used, budget remaining), study end; every study can be replayed to its final state.
- **Per-study log:** final state, path, every report version with sentence→entry links, final-check results, totals over all attempts, wall-clock.
- **Per-round log** (evolution): round, run_id, parent graph, operation-set JSON and size, refiner-input hash; guard, invariant, structural and lint results; VAL mean diff and CI, per-category diffs and CIs, cost delta; decision, reason, wall-clock, GPU-seconds. Not built.
- **Run diagnostics** [DR-0019]: per node and template, calls and outcomes, parse failures by reason (replayed through the runners' own parsers), answer distributions per concept, per-DECIDE activity, OTHER and unmapped rates, `final_check_failed` and `budget_floor`, timing. Printed only from closed sets; never reply or report text, hashes or paths.

### 12.4 Reproducibility

- **Pin everything:** lockfiles (`uv.lock`, `webapp/package-lock.json`); model revisions (commit hashes) and the image processor class; classifier weights and evaluator checkpoints by SHA-256; split manifest hashes; the graph registry (canonical JSON hash, draft/frozen status); the vocabulary hash (`SHA256SUMS`, checked in CI); the template set hash; fixed seeds for splits, bootstrap and probes (per study and draw). A container is not yet written.
- **Pre-registration** (a dated document, after pilots, before any TEST run, R-1a) fixes: outcome and evaluators; the two contrasts; δ, m, τ_c, K, DEV/VAL sizes and compute cuts; the executable library, operation schema, refiner prompt, relation set, condition grammar and linter lists; the frozen vocabulary, **both lexicons**, renderer section order, gate label set and uncertain rule; the template set, manifests and variant whitelist; the quality-flag mode; the computing setup (R-1b); n; exclusion, failure-handling, per-run-improvement, trade-off and transfer rules; measure definitions. All `DRAFT(...)` markers are resolved and their decision records set to final.
- **Release:** code, graphs, prompts, vocabulary and aggregate results. MIMIC-derived content (report text, IDs, images, per-study logs) is never released or committed (§13).

---

## 13. Ethics and data governance

1. **Purpose:** research use only; not a diagnostic device. The reviewer app shows a non-dismissable research-use disclaimer; exported generated reports carry a machine-generated notice [B2.16].
2. **MIMIC-CXR access:** each researcher works under their **own** approved PhysioNet credentialed access and data use agreement; a supervisor's access does not extend to them. The same applies to the RadGraph checkpoint.
3. **Local models only.** MIMIC data are never uploaded to an online service or hosted API, and never placed in a request to any service outside the lab machine. PhysioNet's current guidance on LLM use is read and recorded ⚠.
4. **Keyed study-ID hashing** (HMAC-SHA256, secret key outside the repository) [DR-0014]. Logs and exports carry only keyed hashes and image file hashes.
5. **Storage:** data and run outputs live outside the repository, on access-controlled storage with no personal cloud sync. Scripts refuse output directories inside the repository. Logs with report text or raw model outputs are dataset-derived and never committed.
6. **Repository tooling** never reads real MIMIC files; tests use synthetic fixtures in the documented formats.
7. **Reviewer app:** binds to localhost by default and warns against serving MIMIC-derived content from a reachable host.
8. **Examples and publication:** per-study examples (report text, images) are shown or published only as the data use agreement allows [DECISION before any publication; researchers decide].
9. **Annotation:** whether the institution requires ethics review for an audit is asked of the supervisor first (§20 #17).
10. **Claims:** limited to RQ v0.5 §9, plus the vocabulary scope condition and the output-form condition (§16).
11. **Bias:** single institution, English, adults (assumed, §8.2). Normal/abnormal strata reported; no demographic subgroup claims.

---
## 14. Implementation milestones and acceptance criteria

Durations are not estimated (§20 #18). Status at `c91b46b` [CODE].

| # | Milestone | Acceptance criteria | Status at `c91b46b` |
|---|---|---|---|
| M0 | Environment, data, splits | Lockfile builds; inclusion flow table; manifests hashed; orientation check (50 images); licences recorded | Pipeline built (DR-0014); two model environments; orientation check and licence record pending |
| M1 | Evaluators running, access confirmed | GREEN, CheXbert and RadGraph run on 20 reports; per-study outputs; checkpoints pinned and licences recorded | CheXbert and GREEN adapters, scoring, exports built; RadGraph inference not built; real checkpoints not yet run |
| M2 | Arm A + **P0** (50 PILOT studies) | Parse failures after one retry < 5%; seconds/study and σ_d measured; determinism check; `budget_floor` per decision node and trigger, guidance-call rate, how often each optional check changes an entry; cross-region side-inconsistency rate; `final_check_failed` rate; perception check per concept; the integer call cap (≥ 29) chosen so advised options remain admissible | Arm A, model backends, classifier, P0 runner and diagnostics built; P0 not run |
| M2b | Vocabulary v1.0 | Frequency audit on PILOT + POOL; [CLIN] items signed off or recorded as researcher-defined; lexicon round-trip table for **both lexicons**; vocabulary frozen and hashed | Vocabulary v0.2 draft; round trip not run; second lexicon not written |
| M3 | Seed graph v1 (static) + template library frozen | Invariant validator rejects one hand-made violating graph per check; seed accepted (integer cap, frozen vocabulary hash); every template runs on 20 PILOT studies with parse failures < 5%; guidance prompt gives a parsable suggested-action line in ≥ 95% of calls and finding-assertion advice in < 5%; 50 PILOT studies end-to-end; 100% of regions `assessed` or `not_assessed`; every sentence traced; decisions #39, #43, #46, #47, #48 taken | Validator, executor, runners, code renderer, draft seed, draft templates (V0–V4), reviewer app S1 built |
| M4 | Arm B, matched cap, generic advice | Shared templates incl. guidance; realised calls within 10% of D on PILOT | Provisional template IDs only |
| M5 | **P1 headroom** | Procedure-attributable share with Wilson 95% CI; probes seeded | Not started |
| M6 | **P2 gate noise** | False-accept vs margin curve at planned VAL size, under the §7.5 scoring and cut 2 if adopted; m chosen | Not started |
| M7 | Evolution loop | Refiner returns schema-valid operation sets in ≥ 50% of dry-run rounds [DECISION]; operation applier tested; F-1 to F-4 done; never-editable guard in place; linter blocks 100% of a planted leakage set (incl. non-vocabulary finding terms); one logged dry round | Validator, registry lineage, graph diff only |
| M8 | Pre-registration frozen | Dated document per §12.4, before any TEST run | — |
| M9 | Main runs, in R-1 order | A, B, D on TEST; then evolution, CONFIRM, F₁₋₃ on TEST; computing setup frozen; failure rates reported; no reruns after scoring | — |
| M10 | Analysis | All §11 outputs incl. robustness rule, vocabulary and output-form diagnostics; optional human audit | — |
| M11 (optional) | Reviewer interface | Image, trace, evidence, report, disclaimer; read-only | Stage S1 done (no image view) |
| M12 (optional) | Hand-revised graph (Appendix A) | Before M8 if adopted | — |

---

## 15. Failure modes and fallback scope

| Failure mode | Detected at | Fallback | What can still be claimed |
|---|---|---|---|
| VLM cannot follow structured outputs or perceive findings (misses, over-calls) | Smoke / P0 | Template variants on PILOT; switch VLM (researcher decision) | — |
| Quality flags or other hedging sources hedge most answers | Smoke / P0 | Advisory mode; fix the quality prompt on PILOT (§5.3, §20 #46) | Stated departure if advisory is kept |
| Procedure-attributable errors below threshold | P1 | **A-0:** drop RQ1; run A, B, D and headroom analysis | RQ2; headroom evidence |
| Gate cannot separate edits from noise at affordable VAL size | P2 | RQ1 reported **not testable**; A-0 | Gate-reliability analysis |
| RadGraph checkpoint or inference unavailable | M1 | Drop RadGraph F1; robustness rule uses CheXbert only; audit by term counts; stated | Primary claims unchanged (GREEN) |
| CheXbert checkpoint unusable | M1 | Researcher decision before pre-registration (CheXpert labeler on the same 12 labels, or RadGraph F1 as gate) | — |
| GREEN unparsed rate > 5% on PILOT | M1 / P0 | Fix before pre-registration (DR-0015) | — |
| No clinical sign-off for [CLIN] items | M2b | Draft values, labelled "researcher-defined, not clinically validated" | Same claims, with limitation |
| `OTHER` rate high in D/F | M3 / PILOT | Before freezing only: activate candidate concepts that explain most `OTHER` use; after freezing: report | Scope condition stated |
| Advised options rarely admissible, or `budget_floor` frequent | P0 | Raise the cap within budget; remove the least-used advised option; revisit the reserve rule (§20 #42) | RQ2 as testing a mostly fixed procedure if guidance stays rare |
| Cross-region side inconsistency frequent | P0 | Verifier rule before M3, or restrict overlapping question sets [CLIN] (§20 #43) | Unchanged; rate reported |
| Second lexicon fails its round trip | M2b | Revise on PILOT only; else report the swap analysis as confounded by labeler behaviour | Primary claims unchanged |
| Null result possibly from evaluator insensitivity | M10 | Stated limitation; check CheXbert/RadGraph agreement | "No detectable difference by these evaluators" |
| No radiologist | Any | Omit §10.4 | Automated evaluators only |
| Compute insufficient | P0 | Cuts 1–4, batching, faster GPU (§12.2); raise δ (stated); K = 3 as last resort; keep 3 runs | Larger detectable effect only |
| Refiner yields mostly invalid or broken operation sets | M7 | Improve the refiner prompt on DEV dry runs; else restrict the operation set or cap set size **before pre-registration**, reason recorded [V72-5] | Evolution over the restricted space, stated |
| Guidance mostly vague or finding-asserting | M3 | Revise the guidance template on PILOT; merging guidance into the controller needs researcher approval | Stated departure |
| Merged/split templates fail in PILOT tests | M3 | Drop those operations from the library (before pre-registration) | Evolution without restructuring regions |
| Leakage in an accepted edge | Audit | Retract, re-run from the previous graph, tighten linter, report | — |
| B and D calls cannot be matched | M4/M9 | Cost–error curve; matched-subset sensitivity | Effect at stated cost difference |
| Computing setup changes during TEST | M9 | Re-run D on TEST under the new setup (R-1b) | — |

**Minimum defensible study** [PROJ: Version A reassessment v0.1 §9.2]: A-0 — A, B and D on MIMIC-CXR with one VLM, plus headroom analysis.

---

## 16. Threats to validity not covered by controls

| Threat | Effect | Mitigation / reporting |
|---|---|---|
| **Information and selection asymmetry** (I5) | F uses DEV failure statistics and VAL selection; D neither | Claims per RQ v0.5 §9; Appendix A available; Δ_CONF and Δ_TEST |
| Gate evaluator blind to laterality and severity | Evolution could reduce label errors while side or severity errors grow | GREEN (c)/(d) on CONFIRM and TEST; trade-off test (§11.3) |
| **Gate count has no published radiologist alignment** | The gate optimises label agreement, not a validated error measure | Stated; TEST uses GREEN |
| **Evaluators not validated on our outputs** | Validation on human-written MIMIC reports, not VLM or template text | Robustness rule; round trip; lexicon swap; future work |
| **Training-data overlap with MIMIC-CXR** | The VLM and classifier were trained on data including MIMIC-CXR; evaluators were built on MIMIC-CXR. Overlap with the official test split could inflate absolute scores or favour some arms | Stated limitation (V); check each source's data cards (§20 #51); all arms share the VLM, so contrasts are less affected than absolute scores [INF] |
| **Output form differs between D/F and A/B by construction (lexical advantage)** | Every D/F sentence is a code rendering from a fixed lexicon; only OTHER text (≤ 8 tokens) is free. A and B write free text. **CheXbert:** D/F phrases are round-trip-tested, while A/B free text carries labeler error (weighted-F1 0.798, S02 Table 1), which favours D/F on the gate and the CheXbert check [HYP]. **RadGraph F1:** exact-token matching against references in other words; direction unknown [HYP]. **GREEN:** an LLM judge reading terse, uniform phrases; effect unknown [HYP]. Any D − B difference mixes clinical content with output form | GREEN primary; robustness rule; lexical-advantage check and **lexicon-swap sensitivity** (§11.6 item 10); lexicon frozen on PILOT before any arm result. **Claim boundary [V7-11]:** "D and B differ in output form as well as procedure; the RQ2 contrast does not isolate graph-derived guidance from template rendering." RQ1 is largely protected (D and F share renderer and lexicon) |
| **Wording-changing edits in evolution** | Some structural edits change how the same evidence is worded (e.g. how sides are grouped) | F-2; leave-one-out on accepted structural edits; lexicon-swap analysis |
| **Larger search space** [V72-1] | Free operations raise the chance an operation set passes by noise and make edits harder to attribute | Margin m from P2; leave-one-out; post-hoc categories |
| **Guidance rarely exercised** | The reserve holds back 15 calls at START; if advised options are rarely admissible, arm D is effectively a checklist and RQ2 tests less than it claims | P0 reports guidance-call and `budget_floor` rates; cap chosen with the reserve in mind |
| **Verifier and final check act through code** | Report wording, verifier resolutions and final checks are code rules; the only LLM review left (verifier) changes nothing | Described as code rules with an advisory flag; flag rate reported |
| **Hedging sources compound** | Quality flags, quality notes, verifier rules and indeterminate zooms can turn many sentences into "Possible X" | Per-source rates (§10.2); quality-flag mode decided on PILOT (§20 #46) |
| **Quality flags advisory** (if adopted) | Real quality limitations would no longer hedge findings or suppress negatives | Rates of `quality_flag_not_applied` reported; decision recorded with its evidence |
| **Vocabulary narrows reporting** | Findings outside the vocabulary are flattened into `OTHER` or lost | Data-driven extension (D9); `OTHER` rates; **scope condition** |
| **OTHER text read by evaluators but not attributed** | Scored by the gate, `untraced` by the aggregator | OTHER-naming-an-active-concept rate; OTHER checks |
| **Unsupported negatives** | Checklists invite stating findings absent without assessment | R1, pertinent-negative list, R3w, negative-provenance check, unit tests |
| **Fewer negatives written** | R3w writes unsided negatives only when every asking region said `absent` | Report length (C10); omission category |
| **Evidence-level side inconsistency** | The report can state a concept both one-sided and bilateral | Measured in P0; §20 #43; `final_check_failed` per arm |
| **Misleading mappings** | Enlarged Cardiomediastinum spans several concepts (S02 Table B6); Pleural Other undefined | Many-to-one mapping only; family-collapse sensitivity |
| **Coverage invariant is region-level only** | I1 guarantees each region is examined, not every finding asked | Stated; region scopes in writing; unanswered pertinent negatives reported |
| Text-only renderer loses information the VLM saw | Shorter reports in D/F | Report length and omission category |
| Strength of arm B determines RQ2 | A weak B inflates H2 | Same tools, cap and templates; prompt-effort parity |
| **Generative guidance can hurt** | PG's full-graph guidance scored below no graph on ALFWorld (54.48 vs 72.58, PG Table 3) | Localised guidance; finding-assertion filter; adherence analysis |
| **RQ2 bundles several components** | D differs from B in graph-derived advice, invariants, evidence record, verifier, vocabulary, lexicon and code-rendered output | RQ2 tests the frozen procedure as a whole |
| Topology vs edge text not separated | No claim that graph structure itself matters | Claim "procedure evolution" (RQ v0.5 §9) |
| **Hollow coverage** | Merged nodes give each region less attention | Union question sets; missed-finding guard; §11.6 item 8 |
| **Weaker safety promise** | Quality check removable; verifier behaviour changeable | Stated; gate guards; seed in RQ2 unchanged |
| Departures from PG (§1.2–1.3) | Results do not test PG's published loop unchanged | RQ1 worded "PG-style … adapted" |

**Claim boundaries for the proposal:** "results concern a procedure that reports through a fixed, pre-registered finding vocabulary, and renders its findings in code through a fixed phrase lexicon, so D and B also differ in output form".

**Consequence for RQ v0.6** (not edited here) [V72-1]: "RQ1 tests PG-style evolution in which the refiner adds, deletes and rewires nodes and edges and rewrites edge text, using only the node types, prompt templates and tools of a fixed library (as PG restricts action nodes to available tools), under the safety invariants." Any text describing the edit space as a "typed grammar" is to be replaced.

---

## 17. Evidence that would falsify the main hypotheses

### 17.1 H1 (self-evolution) — counts against [PROJ: RQ v0.5 §3.7]

1. The 95% CI of F̄ − D includes 0 or lies above 0 (§11.1).
2. Validation gain without test gain in ≥ 2 of 3 runs (§11.4).
3. Fewer than 2 of 3 runs have a negative point estimate on TEST (§11.2).
4. A Holm-significant increase in another category accompanies the primary improvement (§11.3).

**Not testable** (distinct from falsified): P2 shows the gate cannot separate edits from noise, or P1 shows headroom below threshold. **Supported but narrowly:** H1 holds while F's realised calls exceed D's materially.

### 17.2 H2 (graph guidance) — counts against [PROJ: RQ v0.5 §4.7]

1. The 95% CI of D − B includes 0 or lies above 0.
2. Fewer missed findings offset by a Holm-significant increase in false findings (§11.3).
3. The difference disappears in the matched-realised-calls subset.

**Qualified:** a significant D − B that is phrasing-dependent under the lexicon swap is reported as such; it limits the claim without counting against H2.

### 17.3 Interpretation matrix

| RQ2 | RQ1 | Interpretation |
|---|---|---|
| D < B | F̄ < D | Graph guidance helps, and self-evolution improves the graph |
| D < B | F̄ ≈ D | Guidance helps; evolution adds nothing detectable |
| D ≈ B | F̄ < D | Evolution improved a seed that did not beat B; compare F̄ with B (exploratory) |
| D ≈ B | F̄ ≈ D | No evidence that PG-style guidance or its evolution helps here |

No row supports "automatic evolution beats a human revising the graph with the same information" (RQ v0.5 §9). "Graph guidance" means the frozen procedure as a whole (§16).

---

## 18. Proposed system diagram

```mermaid
flowchart TB
  VOC[(Frozen canonical vocabulary\nconcepts, question sets, lexicon,\nevaluator mappings)]
  subgraph Inference["Per-study execution (arms D and F)"]
    IMG[(Frontal CXR)] --> QC[QUALITY_CHECK\nVLM; removable;\nflags need a reason]
    QC --> R1[ASSESS_REGION 1..R\nVLM: findings + yes/no blocks]
    R1 -->|condition true: side trip| TRG[Triggered checks\nZOOM / SECOND_READ / PROBE\n= support on entries]
    TRG --> DEC
    R1 --> DEC{DECIDE\nonly proceed: no calls\nelse guidance LLM advice\n+ controller choice}
    DEC -->|OPTION, admissible| OPT[Advised check\nZOOM / SECOND_READ / PROBE]
    OPT --> NEXTR[next region]
    DEC -->|NEXT = proceed| NEXTR
    NEXTR --> R1
    NEXTR -->|after last region| REC[RECORD\nbilateral merge]
    REC --> VER[VERIFY_EVIDENCE\ncode rules + advisory LLM flag;\nno additions, no new absents]
    VER --> GEN[GENERATE_REPORT\ncode rendering from the lexicon\nfixed section order; no model]
    GEN --> FC[FINAL_CHECK\ncode repairs and checks; no model;\nfailures recorded]
    FC --> OUT[Findings report + trace]
  end
  VOC -.-> R1
  VOC -.-> GEN

  subgraph Evolution["Offline evolution (F1-F3), DEV/VAL only"]
    OUT -.DEV report text.-> EV1[CheXbert gate evaluator\n12 labels, uncertain = asserted]
    EV1 --> AGG[Aggregator\ninverse map -> owner regions\ntext-free statistics]
    AGG --> REF[Refiner LLM\nPG-style operation set,\nany size, fixed library]
    RM[(Rejection memory)] --> REF
    REF --> VAL[Never-editable guard\n+ validator I1-I4, I1b, B1-B9\n+ linter]
    VAL -->|fail| RM
    VAL -->|pass| GATE{Strict gate on VAL\npaired bootstrap, margin m,\nguard categories, cost cap}
    GATE -->|reject| RM
    GATE -->|accept| REG[(Graph registry\nnew incumbent)]
  end

  REG -. frozen graph .-> Inference
  REG -. once per run .-> CONF[CONFIRM diagnostic\nΔ_CONF]
  OUT -. TEST text, once .-> EV2[GREEN test evaluator\n+ CheXbert/RadGraph robustness\n+ lexicon-swap re-rendering] --> STATS[Paired analysis\nD−B, F̄−D\n+ optional human audit]
```

---

## 19. Comparison of experimental conditions

| | A Single pass | B No-graph agent | D Seed graph | F₁₋₃ Evolved |
|---|---|---|---|---|
| Question served | Anchor | RQ2 comparison | RQ2 intervention; RQ1 comparison | RQ1 intervention |
| VLM / LLM / tools | VLM only | Same all | Same all | Same all |
| Invariants (coverage, verification, evidence-only, final check) | No | No | Yes (seed backbone) | Yes (structure may differ) |
| Evidence record; report from evidence | No | No | Yes | Yes |
| Canonical vocabulary and lexicon | No (free text) | No (free text) | Yes (frozen) | Yes (same file) |
| Report text form | Free text | Free text | Code rendering from the lexicon | Same as D |
| Verifier and final check | No | Generic self-critique | Code rules; advisory verifier flag | Same |
| Guidance LLM advice | No | Generic (tool descriptions) | From 2-hop subgraph, at DECIDE nodes with an admissible option | From evolved subgraph |
| Optional checks | No | Free choice after generic advice | Triggered and advised (graph-admissible) | Same, evolved graph |
| Call cap | 1 | = D mean realised (PILOT) | Cap (≥ 29 for the seed) | Cap (gate- and B5-enforced) |
| Uses DEV failure statistics / VAL selection | No | No | No | Yes |
| Runs | 1 | 1 | 1 (reused for both RQs) | 3 evolution runs |
| TEST order (R-1) | Before evolution | Before evolution | Before evolution | After evolution and CONFIRM |
| Status | Included (cheap) | **Essential** | **Essential** | **Essential** (dropped in A-0) |

---

## 20. Unresolved design decisions

Numbers continue those of v0.7. Settled items are kept short.

| # | Decision | Recommendation / status | Due |
|---|---|---|---|
| 1 | RQ1 wording "PG-style … adapted" | **Decided** 2026-10-16 | — |
| 2 | Supervisor confirmation of RQ1 primary / RQ2 secondary | Open | Pre-registration |
| 3 | Hand-revised graph (Appendix A) | Add if time allows | M12 |
| 4 | VLM | **MedGemma-4B chosen for PILOT** (2026-11-20); whether it stays for the experiment is confirmed after P0, before templates are frozen | After P0 |
| 5 | Text LLM for guidance, controller, verifier review, refiner | The VLM in text mode for all roles unless refiner quality is poor in M7 | M7 |
| 6, 9, 19, 20, 24, 25, 28–31 | Evaluator roles; closed vocabulary; no edit cap; invariant protection; separate guidance LLM; D1–D16 decisions | **Decided** (v0.3–v0.6) | — |
| 7 | One DECIDE per region | **Decided** (DR-0012 D3) | — |
| 8 | Text-only writer | **Decided**; now a code renderer (W-1) | — |
| 10 | Condition grammar | Draft implemented (DR-0006); **grammar** frozen at pre-registration [V72-2] | M8 |
| 11 | K, VAL size, m, τ_c (incl. `not_assessed` guard), false-accept target | K = 4; VAL ≥ 400; m from P2 at ≤ 5% | M6/M8 |
| 12 | Probe attribution inside evolution rounds | Only if P0 cost allows | M7 |
| 13 | CONFIRM role and size | Diagnostic only; size with cut 4 | M8 |
| 14 | Per-run improvement, trade-off and transfer rules (§11.2–11.4) | As specified | M8 |
| 15 | Headroom threshold for A-0 | Set after P0 | M5 |
| 16 | Patient-level splitting | **Resolved** by MIMIC-CXR subject IDs (D-1) | — |
| 17 | Radiologist availability; ethics review | Ask supervisor | M10 |
| 18 | GPU access, compute platform and timeline | Lab GPU machine (type to confirm) | Before P0 |
| 21 | Allowed region merges | Right + left lung; pleura + both lungs (manifest) | — |
| 22 | Verifier V1–V3; final check | **Decided:** V1–V3; F1 only, no model call (V7-5, W-1, W-2) | — |
| 23 | Leave-one-out attribution | Yes if compute allows | M10 |
| 26 | Guidance wording and advice length cap | Adapt PG App. B.5; cap applied as a token cap (B2.13), value `DRAFT(spec§20#26)` | M3 |
| 27 | Generic tool descriptions for arm B | Written before any results | M4 |
| 32–38 | **[CLIN]** pertinent negatives (D3); Pneumonia excluded (D7); severity scales (D13; none active); region scopes (D17); candidate activation (D9); owner regions; device subtypes | Drafts in the vocabulary; clinical confirmation | M2b |
| 39 | Classifier mapping table and thresholds | Table fixed (10 concepts, DR-0019); thresholds 0.5 placeholder, chosen on PILOT | M3 |
| 40, 41 | **[CLIN]** seed region order; seed checks and wording, incl. the unsided-entry and device rules (W-3) | As in DR-0012, DR-0010 | M3 |
| 42 | Whether the reserve leaves enough budget; the integer cap (≥ 29) | From P0 | P0 |
| 43 | Cross-region side inconsistency (CC-3): verifier rule (side `n/a`), restricting overlapping question sets [CLIN], or report only; the acceptable-rate threshold is itself a decision | Decide from the P0 rate | M3 |
| 44 | Pleura splits (E10) | **Resolved** by V72-1/V72-4: allowed once F-1–F-4 are done | M7 |
| 45 | Refiner prompt text and operation-schema details | Write on PILOT/DEV dry runs | M7 |
| **46** | Quality-flag mode for the experiment (`hedge` or `advisory`), and the quality prompt | P0 and smoke default `advisory` (researcher decision 2026-11-20); decide on PILOT | M3 |
| **47** | Verifier's advisory LLM review: keep or drop | Measure its `llm_flag` rate in smoke or P0 first; drop if mostly false | M3 |
| **48** | Region-read template set (V0–V4) | Choose from MIMIC PILOT results (D-2) | P0 / M3 |
| **49** | Compute cuts (§12.2) | Cut 1 yes, built at M7 if determinism holds; **cut 2 before P2** (lean yes); cuts 3–4 after P0/P2, before M8 | P2 / M8 |
| **50** | Reason for excluding GREEN (e)/(f) on MIMIC-CXR (§10.1) | To restate | M8 |
| **51** | Training-data overlap of VLM, classifier and evaluators with the MIMIC-CXR official test split | Check each source; state as a limitation | M8 |
| **52** | Sided negative phrase (vocabulary `absent_sided`, unused) | Only with a passing D14 round trip | M2b |
| **53** | Fallback A-0 vs full design | After P1/P2 and against the deadline; decide early if time is short | After P2 |

---

## 21. Minimum viable experimental plan

**Goal:** answer RQ2 and decide, on evidence, whether RQ1 is testable, at minimum cost.

1. **Data:** MIMIC-CXR frontal + Findings; PILOT 150; TEST from the official test split, sized from P0 (planning 350–500).
2. **Models:** MedGemma-4B (VLM and text roles), the classifier; GREEN + CheXbert (+ RadGraph if built).
3. **Vocabulary:** freeze vocabulary v1.0 and both lexicons (M2b) before D is frozen.
4. **Build:** arm A; executor + seed graph (D) with guidance; arm B with generic advice and matched cap.
5. **Pilots:** P0 (50 studies: cost, parse failures, σ_d, determinism, guidance-call and `budget_floor` rates, perception check, the call cap); P1 headroom (100 studies, k = 5 seeded probes); P2 gate noise (null edits on repeated VAL draws).
6. **Decision gate:** headroom ≥ threshold and margin feasible → full design in R-1 order. Otherwise (A-0): pre-register and run A, B and D on TEST.
7. **Analysis:** D − B (and F̄ − D if run) with bootstrap CIs; stability; trade-offs; transfer; category profile; coverage, contradiction and cost; robustness rule; vocabulary and output-form diagnostics (incl. lexicon swap); optional audit.

**Cost:** from P0 measurements (§12.2).

---

## Appendix A — Optional hand-revised graph

**Status:** optional (RQ v0.5 §8.3; §20 #3).
- **Question answered:** does automatic evolution beat one informed manual revision with the same information?
- **Input:** the Σ produced by the seed on DEV₁ in round 1.
- **Constraints:** same executable library, invariants and frozen vocabulary; up to K operation sets; fixed logged time budget (e.g. 3–4 hours); completed before any VAL, CONFIRM or TEST result is seen; all edits and reasons logged.
- **Execution:** static (§6.2); TEST once; optionally CONFIRM.
- **Contrast:** F̄ − M, exploratory unless pre-registered; if pre-registered, tested only if F̄ − D is significant.
- **Claim enabled:** "automatic evolution adds (or does not add) value beyond one informed manual revision by one researcher under a stated budget".

---

## Appendix B — Implementation correspondence

### B.1 Where the design lives in the code (`main` at `c91b46b`)

| Spec area | Module(s) |
|---|---|
| Graph model, I/O, registry (§3.1, §6, §12.4) | `src/chestxpg/graph/` |
| Validator, linter, templates manifest (§3.4, §7.4) | `src/chestxpg/validation/` |
| Condition language (§3.3) | `src/chestxpg/conditions/` |
| Vocabulary, question sets, schemas, lexicon (§4.5) | `src/chestxpg/vocab/` |
| State and evidence rules (§4.1, §4.5) | `src/chestxpg/state/` |
| Executor, DECIDE, reserve, failures (§4.2–4.3, §5.2) | `src/chestxpg/executor/` |
| Node runners incl. code renderer and final check (§5.1–5.5) | `src/chestxpg/executor/runners/` |
| Backend protocols, stubs, scripted (§2) | `src/chestxpg/backends/` |
| Real model backends, templates, crops, classifier (§2, §3.2, §12.1) | `src/chestxpg/models/`; `config/models.example.yaml`, `config/templates/`, `config/classifier_table.yaml` |
| Arm A (§9.1) | `src/chestxpg/arms/` |
| Data pipeline (§8) | `src/chestxpg/data/`; `scripts/prepare_data.py`, `export_references.py` |
| Evaluators, scoring, exports (§7.5, §10) | `src/chestxpg/evaluation/`; `scripts/score_reports.py`, `export_reports.py` |
| Logging, measures (§10.2, §12.3) | `src/chestxpg/tracing/` |
| Run diagnostics (§12.3) | `src/chestxpg/diagnostics/`; `scripts/diagnose_run.py` |
| P0 runner, smoke test (§6, §14 M2) | `scripts/run_pilot.py`, `scripts/smoke_test_models.py` |
| Visualisation, diff, reviewer app (§7.4 audit, M11) | `src/chestxpg/viz/`, `src/chestxpg/webapi/`, `webapp/` |
| Seed graph | `scripts/build_seed_graph.py`, `graphs/seed-v0-draft.json`, `graphs/templates.txt`, `graphs/arm_templates.txt` |

### B.2 Code changes and their status

Status from commit history and decision records at `c91b46b` (to be confirmed by the next consistency check, Appendix C).

| # | Change | Basis | When | Status |
|---|---|---|---|---|
| B2.1–B2.3 | Validator: one `NEXT` per node; ASSESS_REGION `max_calls` = 2; B7 template names covers and input | V7-3 | Before M3 | Done |
| B2.4 | Trace and count calls made before an exception | §4.2 | Before P0 | Done |
| B2.5 | F2 template fallback | V7-4 | — | Moot (W-1) |
| B2.6 | Remove F3 | V7-5 | — | Done |
| B2.7 | F-2: crop-aware bilateral merge | V72-4 | Before M7 | **Open** |
| B2.8 | OTHER checks (negation, excluded/derived terms); OTHER-naming-active measure | V7-9 | Before M3 | Done |
| B2.9 | Classifier support on `indeterminate` neutral | V7-12 | Before M3 | Done |
| B2.10 | Reserve written at START and checked | V7-13 | Before freezing | Done |
| B2.11 | Drop `RegionState.n_calls` | V7-16 | — | Done |
| B2.12 | PROBE: fixed temperature and per-study seed | V7-15 | Before M5 | **Partly:** temperature fixed (0.7, draft); per-study seed open |
| B2.13 | Advice length cap | §20 #26 | Before M3 | Done (value draft) |
| B2.14 | Runs refuse non-frozen graphs on CONFIRM/TEST; executor checks the vocabulary hash | §6.2 step 1 | Before M8 | **Open** (P0 runner refuses CONFIRM/TEST) |
| B2.15 | Per-study wall-clock logged | §6.2 step 7 | Before P0 | Done |
| B2.16 | Report export keyed by hash, machine-generated notice | §6.2 step 5, §13 | Before M9 | Done |
| B2.17 | Guidance-call rate; failures per node, decision node and trigger | §10.2, §9.3 | Before P0 | Done |
| B2.18 | Never-editable guard (fields and operations) | §7.3 | M7 | **Open** |
| B2.19 | Second lexicon and re-rendering from logged evidence | V7-11 | M2b / before M10 | **Open** |
| B2.20 | Stale fixture comments | — | — | Done |
| B2.21 | Code checks on template output | CC-1 | — | Done; superseded by `final_check_failed` (W-1) |
| B2.22 | Contradiction rule (b) keyed by (concept, OTHER text) | CC-2 | Before P0 | Done |
| B2.23 | Controller budget after the DECIDE node's own calls | CC-6 | Before M3 | Done |
| B2.24 | Crop restriction in B7 | CC-4 | — | Withdrawn (V72-1) |
| B2.25 | Cross-region side-inconsistency measure | CC-3 | Before P0 | Done |
| B2.26 | Revisit-cap refusal test in the suite | — | — | Done |
| B2.27 | F-1: side-aware `assertion_conflict` | V72-4 | Before M7 | **Open** |
| B2.28 | F-3: invariant I1b with a violating fixture | V72-4 | Before M7 | **Open** |
| B2.29 | F-4: split-pleura equivalence test | V72-4 | Before M7, after B2.7, B2.27, B2.28 | **Open** |
| B2.30 | Operation-set schema and applier | V72-1 | M7 | **Open** |
| B2.31 | Post-hoc edit classifier (diff → E1–E12 + other) | V72-1 | Before M10 | **Open** |
| B2.32–B2.36 | Code renderer; single-pass F1; costs and seed rebuild; templates retired; measures | W-1 | — | Done |
| B2.37 | FINAL_CHECK without model call; seed worst case 29, reserve 15 | W-2 | — | Done (DR-0010, 0012, 0017) |
| B2.38 | SECOND_READ targets and B9 rules; classifier backend and table | S-1 | — | Done (DR-0019) |
| B2.39 | Quality-flag reasons; advisory mode | DR-0010 (2026-11-20) | — | Done |
| B2.40 | Severity not asked; zone/side coerced to `n/a` | DR-0004, DR-0010 (2026-11-20) | — | Done |
| B2.41 | Device sentence once; unsided entry joins both sides | W-3 | — | Done (DR-0010) |
| B2.42 | Arm B | §9.1 | M4 | **Open** |
| B2.43 | RadGraph inference | §10 | M1 | **Open** |
| B2.44 | Evolution aggregator, refiner, per-round log | §7 | M7 | **Open** |
| B2.45 | Statistics (§11) | §11 | Before M10 | **Open** |

---

## Appendix C — Statements for the next consistency check

To check against `main` at `c91b46b` or later; report each as **supported**, **not supported** or **unclear**, with file and test.

**C.1 Behaviour v0.8 states as implemented:**
1. A D/F study makes no model call at GENERATE_REPORT or FINAL_CHECK; the report equals the rendering of the evidence in the fixed section order (§2.1).
2. FINAL_CHECK never regenerates or replaces the report; a failing code check logs `final_check_failed` with the check names.
3. The seed's B5 worst case is 29 and its reserve at START is 15.
4. A graph with a final-check variant other than F1 fails I4.
5. `unsupported_negative` is zero on the integration corpus.
6. A SECOND_READ attaches support only to entries of its target concepts; B9 refuses a target that is not active, not in the table, or not asked where the node hangs off.
7. A quality flag without a listed reason is ignored and logged; in `advisory` mode no flag is stored.
8. A finding invalid only in zone or side (where `n/a` is allowed) is kept with `n/a` and logged `attribute_coerced`; a wrong side in a lung read is still dropped.
9. A concept's definite devices on several sides give one sentence; traceability and laterality accept it.
10. Every statement of v0.7 C.1 still holds, except those superseded by W-1/W-2 (C.1.1, C.1.3, C.1.10 costs).

**C.2 Pending until implemented** (report as "pending"): B2.7, B2.12 seed, B2.14, B2.18, B2.19, B2.27–B2.31, B2.42–B2.45. After implementation:
1. A right-crop `absent` and a left-crop `present_*` of one concept in one region produce no `assertion_conflict`; a full-image `absent` and a crop `present_*` still do (F-1).
2. A right-crop and a left-crop `present_*` of one concept merge into one `bilateral` entry (F-2).
3. A graph reading the pleura on one crop only fails I1b; full-image or both-crop reads pass (F-3).
4. The split-pleura graph gives the seed's report in the bilateral, one-sided and normal cases (F-4).
5. The seed's behaviour is unchanged by F-1 and F-2.
6. An operation set touching a never-editable field is rejected before validation (B2.18).
7. Whether an E9 merge changes report wording for the same perception.

---

## Appendix D — Decision index

| ID | Date | Decision (short) | Where in v0.8 |
|---|---|---|---|
| D1–D17 | 2026-10-16 | Vocabulary, assertion states, gate scoring | §4.5, §7.5 |
| V7-1 … V7-17 | 2026-10-21 | `study_normal` order (1); QUALITY_CHECK not conditional (2); validator gaps (3); F2 fallback (4, moot); F3 removed (5); LLM-only flag keeps report (6, moot); pleural merge (7, superseded by CC-4, then V72-4); linter term list (8); OTHER checks (9); rerun budget (10); lexical-advantage threat and lexicon swap (11); classifier on indeterminate neutral (12); reserve field (13); hemithorax crops only (14); PROBE temperature and seed (15); drop `n_calls` (16); seed SECOND_READ property (17) | §3–§5, §7, §11, §16 |
| CC-1 … CC-6 | 2026-10-28 | Template output checked (1, superseded by W-1); rule (b) by (concept, OTHER text) (2); cross-region side inconsistency measured, decided from P0 (3); E10 out (4, superseded by V72-1/V72-4); V7-17 for the seed only (5); controller budget after DECIDE calls (6) | §4.3, §5.4, §5.5 |
| V72-1 … V72-5 | 2026-10-28 | Free PG-style evolution over a fixed library (1); free conditions in a frozen grammar (2); free edge text, linter only (3); side-handling fix F-1–F-4, I1b (4); fallback before pre-registration only (5) | §3.3, §3.4, §7.3 |
| D-1 | 2026-11-04 | MIMIC-CXR primary dataset; keyed hashing | §8, §13 |
| V | 2026-11-06 | VLM candidates; MIMIC training a stated limitation | §12.1 |
| E | 2026-11-06/07 | Evaluator sources and rules | §10 |
| T | 2026-11-10 | Prompt template library | §3.2 |
| W-1 | 2026-11-13 | No model call in GENERATE_REPORT; F1 only | §2, §3.2, §5.5 |
| R-1, R-1a–c | 2026-11-13 | Run order; RQ1 pre-registered before TEST; setup frozen; D run once | §6.1 |
| D-2 | 2026-11-13 | Public images for setup only | §6.1, §8.1 |
| S-1 | 2026-11-17 | SECOND_READ targets; classifier | §3.1, §3.4 B9, §12.1 |
| W-2 | 2026-11-19 | No model call in FINAL_CHECK; worst case 29, reserve 15 | §3.2, §4.3, §5.5 |
| W-3 | 2026-11-19 | Device sentence once; unsided entry joins both sides [CLIN]; verifier review kept for now | §4.5, §20 #47 |
| — | 2026-11-20 | Quality-flag reasons; advisory mode; severity not asked; zone/side coerced; OTHER full stop; MedGemma-4B for PILOT; V4 without the width line | §3.2, §5.2, §5.3, §12.1 |

---

### Change log
- **v0.1–v0.6 (2026-10-13 to 2026-10-16):** first specification; core arms; invariants and no edit cap; separate guidance LLM; evaluators by published evidence; canonical vocabulary, assertion states and gate scoring (D1–D17).
- **v0.7 (2026-10-21):** implementation delta folded in; Table A (V7-1 to V7-17) and Table B adopted; lexical-advantage threat strengthened.
- **v0.7.1 (2026-10-28):** consistency-check decisions CC-1 to CC-6.
- **v0.7.2 (2026-10-28):** free PG-style evolution over a fixed library (V72-1 to V72-5); side-handling fix; I1b.
- **v0.7.3 (2026-11-13):** W-1, report rendered in code; F1 only.
- **v0.8 (2026-11-20):** consolidation of v0.7–v0.7.3 with D-1, D-2, R-1, V, E, T, S-1, W-2, W-3 and the researcher decisions of 2026-11-20; MIMIC-CXR data section; run order; measured compute and compute cuts; data governance; open decisions #46–#53; B.2 status; history tables replaced by the decision index (Appendix D).
