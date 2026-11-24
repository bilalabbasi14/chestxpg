# 0012 — Seed graph `seed-v0-draft`

- **Date:** 2026-10-20
- **Status:** draft
- **Spec:** §1.2, §1.3, §3.1–3.4, §4.3, §4.4, §5.4–5.5, §6, §7.3–7.5, §9.2, §10.5, §12.2;
  §20 #7, #21, #22, #39; decisions 0003, 0004, 0005, 0007, 0008, 0009, 0010
- Decided by: Bilal · Reviewed by: (pending)

## Context
The seed graph has two roles at once (§1.2, §1.3):
1. **Arm D (RQ2).** It is the graph whose guidance is compared with a matched no-graph
   agent. For that comparison to be about PG-style guidance, the seed must actually use the
   guidance mechanism: the guidance LLM reading the local subgraph at decision points
   (§4.3). If every check were triggered automatically, no guidance call would ever happen
   and arm D would be a fixed checklist.
2. **Starting point of evolution (RQ1).** PG's Mode 3 starts from an expert prior and
   evolves it.

The spec fixes the backbone (§4.4), the node library and its costs (§3.2), the invariants
and checks (§3.4), the condition language (§3.3) and the verifier and final-check variants
(§5.4–5.5). It leaves open the decision points (§20 #7), the allowed merges (#21), the
variant choice (#22) and the classifier mapping (#39), and it does not say which optional
checks the seed carries or what its edge text says.

### Evidence that shapes the design
| Evidence | Consequence for the seed |
|---|---|
| In PG, a hand-crafted expert prior **lowered** MultiChallenge success from 87.50 to 58.93 (n = 56); iterative evolution recovered it to 92.86 (PG, Table 2) | Keep the seed **lean**. A heavy prior is a risk, not a safeguard; evolution can add checks and the gate rejects bad ones (§7.5) |
| Full-graph generative guidance scored **below no graph** on ALFWorld (54.48 vs 72.58; PG, Table 3) | Guidance context must stay local; the executor already uses the 2-hop subgraph (§4.3) |
| RadAgents: workflow-template guidance is close to ReAct on report metrics (CheXbert macro-F1 45.5 vs 44.9; RadAgents, arXiv:2509.20490 v3) ⚠ | Expect a small RQ2 effect; do not over-engineer the seed hoping for a large one |
| A formatted checklist did **not** reduce satisfaction-of-search errors for 20 radiologists and gave a lower ROC area than a verbal protocol (0.68 vs 0.75); *Acad Radiol* 2006;13(3):296–304, as reported by AuntMinnie ⚠ | A systematic region order is a convention, not proven to help human readers. Its value for a VLM whose region reads are independent (§2) is a hypothesis RQ2 tests, not a given |
| Deterministic crops (ZOOM, §3.2) are the smallest extension that can address some perception and laterality errors without a new model | Crops appear in the seed through ZOOM |

⚠ = confirm against the primary source before citing in the proposal: the RadAgents table
reference, and the checklist study, whose primary article has not been read (only the news
report and the University of Iowa record).

### Design principles
- **P1 — Exercise PG guidance.** Some decision points must offer a real choice (an
  `OPTION` edge plus `proceed`).
- **P2 — Lean but complete.** Every check type that evolution may later add or remove
  appears at least once, so the refiner sees a working example of each; nothing beyond that.
- **P3 — Deterministic by default.** Only checks reproducible at temperature 0 (D7).
- **P4 — Cheap under the reserve.** The reserve for guaranteed steps (decision 0007) holds
  back 19 calls at the start of a study; optional checks must stay few enough to remain
  admissible.
- **P5 — Spec-literal where the spec decides.** Researcher choices only where it does not,
  each marked.

**[CLIN]** marks a researcher-defined choice that still needs clinical sign-off.

## Decision

### D1–D13
| # | Decision | Basis | Alternatives and why not |
|---|---|---|---|
| D1 | **Region order** = the spec's coverage-list order: airway/mediastinum → right lung → left lung → pleura → heart → bones/soft tissue → devices **[CLIN]** | §3.1 coverage list. It follows the ABCDE review scheme (A airway, B lungs and pleura, C cardiac, D diaphragm — folded into pleura in v0.6 — E everything else, including devices), as used by RadAgents (§2.2, citing Hodler et al. 2019) and in teaching material (Geeky Medics) | **Devices first**, common in ICU reading (not verified). Region reads are independent (§2), so the order matters mainly for which region's optional checks get budget first. Evolution can reorder (§7.3 E4) |
| D2 | **Backbone:** START → QUALITY_CHECK → 7 × (ASSESS_REGION → DECIDE) → RECORD → VERIFY_EVIDENCE (V1) → GENERATE_REPORT → FINAL_CHECK (F1) → END | §4.4, §5.4–5.5. Recording happens inside ASSESS_REGION (decisions 0005, 0010); RECORD only runs the bilateral merge (R6), which needs all reads and zooms done | One RECORD per region, as in the §4.4 sketch: six no-op nodes. **One RECORD before VERIFY** is sufficient |
| D3 | **A DECIDE after every region**, including regions without options | §20 #7 recommendation; §4.4 "one decision point per region, skipped when only `proceed` is admissible". Such a DECIDE costs 0 calls (decision 0009 amendment) | Fewer DECIDEs. Rejected: optional nodes may only be added on edges leaving ASSESS_REGION or DECIDE (B3), so a DECIDE per region gives evolution a place to add advised checks |
| D4 | **All 7 regions read on the full image** | Keeps the seed simple and avoids the open pleural side-crop merge (O3). Crops enter through ZOOM (D5, D6) | Side crops for lungs and pleura in the seed. Deferred: evolution can introduce them (E10, E12) once O3 is resolved |
| D5 | **Triggered checks** (fire when the condition holds): from the pleura read, a ZOOM on the patient-side hemithorax crop when **pleural effusion** or **pneumothorax** is `indeterminate` with side left, right, bilateral or unspecified; `n/a` fires both sides. 4 ZOOM nodes | §3.1 example (effusion, left crop, indeterminate), extended to pneumothorax: both are pertinent negatives with a side, where a wrong side or a missed finding matters most. `n/a` is the unspecified side (decisions 0004, 0005) | Also trigger on `present_probable`. Rejected: V1 already keeps probable findings; a zoom adds cost without a defined resolution benefit |
| D6 | **Advised checks** (offered at DECIDE; the guidance LLM advises, the controller chooses): right and left lung DECIDE — ZOOM on that hemithorax for **consolidation** or **lung lesion** when `indeterminate` (2 options per lung); heart DECIDE — SECOND_READ (classifier) when **cardiomegaly** is `present_probable` or `indeterminate` **[CLIN]** | P1: real choices at 3 of 7 decision points. Consolidation is a pertinent negative; lung lesion is a weak labeler class (CheXbert F1 0.664, S02 Table 2) where a closer look is plausible. Cardiomegaly is a global measurement where a crop does not help but an independent classifier can count as independent support under V1 (§5.4) | Advised checks in every region: rejected under P2 and P4. No advised checks: rejected under P1 |
| D7 | **No PROBE in the seed** | PROBE samples at temperature > 0 (§9.2; draft 0.7 in decision 0010). §6 step 3 requires identical outputs on re-runs, and the gate caches incumbent scores only if runs are deterministic (§7.5). PROBE is the attribution instrument (§10.5), not a seed check | One PROBE. Rejected: arm D would be non-deterministic. If evolution may add PROBE (E1), its sampling needs a fixed per-study seed first (O4) |
| D8 | **Verifier V1, final check F1** | §4.4; §20 #22 | — |
| D9 | **Edge text is procedural only**, in the spec's own phrasing patterns (§3.1 example; §7.4), and passes the B8 linter **[CLIN] for wording** | §4.3, §7.4 | — |
| D10 | **Allowed region merges** (for E9): right lung + left lung; pleura + both lungs | §20 #21 recommendation | Further merges (heart + airway/mediastinum): deferred; templates can be added later |
| D11 | **Template manifest:** one committed file listing every template ID the seed and evolution may use | §3.2 template library; B7 | — |
| D12 | **Classifier mapping:** a draft label → concept table with cardiomegaly only | §20 #39 is open | The full mapping now. Rejected: it depends on the classifier chosen at M3 (O5) |
| D13 | **Identity and status:** `graph_id` `seed-v0-draft`; call cap `"<set from P0>"`; `vocabulary_sha256` null; registered as `draft`; never frozen before P0 and M2b | §3.1; decisions 0008, 0009 | — |

### Structure (30 nodes)
| Group | Nodes |
|---|---|
| Endpoints | `start`, `end` |
| Backbone | `quality_check`; `assess_airway_mediastinum`, `assess_lung_right`, `assess_lung_left`, `assess_pleura`, `assess_heart`, `assess_bones_soft_tissue`, `assess_devices` (all `input: full_image`, `max_calls: 2`); `decide_<region>` after each; `record`; `verify` (`V1_independent_support`); `generate_report`; `final_check` (`F1_full`) |
| Triggered (from `assess_pleura`) | `zoom_effusion_left`, `zoom_effusion_right`, `zoom_pneumothorax_left`, `zoom_pneumothorax_right` |
| Advised | `zoom_consolidation_right`, `zoom_lesion_right` (from `decide_lung_right`); `zoom_consolidation_left`, `zoom_lesion_left` (from `decide_lung_left`); `second_read_heart` (from `decide_heart`) |

Edges (relation rules of the decision 0009 amendment):
- `NEXT` along the backbone; each DECIDE has exactly one `NEXT` (= `proceed`) to the next
  region's ASSESS_REGION, or to `record` after devices.
- `TRIGGERS` from `assess_pleura` to the 4 pleural zooms; each returns by `NEXT` to
  `decide_pleura`.
- `OPTION` from the 3 DECIDEs to their advised checks; each returns by `NEXT` to that
  DECIDE's `proceed` target.

Other graph fields: `cycle_policy` as in the §3.1 example (`allow_cycles: true`,
`max_revisits_per_node: 1`; the seed has no cycle), `reserved_for_guaranteed:
"<computed>"` as in §3.1 (the executor computes the reserve itself, decision 0007),
`vocabulary_version` `0.1.0-draft`.

### Conditions and edge text
| Edge | Condition | Guidance | Pitfalls |
|---|---|---|---|
| `assess_pleura → zoom_effusion_left` (TRIGGERS) | `any(e.concept=='PLEURAL_EFFUSION' and e.side in ['left','bilateral','n/a'] and e.assertion=='indeterminate')` | Re-examine the left costophrenic region on the left-hemithorax crop before recording. (§3.1) | Do not change an entry unless the re-read is independent and agrees with another source. (§3.1) |
| `assess_pleura → zoom_effusion_right` | as above with `['right','bilateral','n/a']` | Same, right side | Same |
| `assess_pleura → zoom_pneumothorax_left` / `_right` | as the effusion rows with `PNEUMOTHORAX` | Re-examine the left (right) pleural space for pneumothorax using the left- (right-) hemithorax crop. | Same |
| `decide_lung_right → zoom_consolidation_right` (OPTION) | `any(e.concept=='CONSOLIDATION' and e.region=='lung_right' and e.assertion=='indeterminate')` | Re-examine the right lung for consolidation using the right-hemithorax crop. | Do not change an entry unless an independent source agrees. |
| `decide_lung_right → zoom_lesion_right` (OPTION) | as above with `LUNG_LESION` | Re-examine the right lung for pulmonary nodule or mass using the right-hemithorax crop. | Same |
| Left-lung options | mirror with `lung_left` and the left crop | mirror | Same |
| `decide_heart → second_read_heart` (OPTION) | `any(e.concept=='CARDIOMEGALY' and e.assertion in ['present_probable','indeterminate'])` | Re-examine the heart for cardiomegaly using the classifier second read. | Do not change an entry unless the classifier agrees with another source. |

Edge text names active concepts by display name only and has no prevalence, co-occurrence
or numeric content (§7.4); it passes B8 and B9.

### Worst-case calls and the reserve
With the two B5 amendments to decision 0009 (a DECIDE costs 2 calls only with an `OPTION`
edge; every triggered side trip counts):

| Item | Calls |
|---|---|
| QUALITY_CHECK | 1 |
| 7 × ASSESS_REGION (1 + parse retry) | 14 |
| DECIDE with options (3 × 2) | 6 |
| Triggered zooms (all 4 can fire) | 4 |
| Advised checks (one per DECIDE with options) | 3 |
| VERIFY_EVIDENCE + GENERATE_REPORT | 2 |
| FINAL_CHECK F1 (1 + one regeneration × 2) | 3 |
| **Worst case** | **33** |

Reserve at START (decision 0007): 14 + 1 + 1 + 3 = **19**. A typical study without retries
or conflicts needs about 12–14 calls, inside the §12.2 planning range of 12–20.

**Validation status.** The call cap is the placeholder `"<set from P0>"` (§3.1), so
`validate` reports **B5 as the only failure** ("call cap is the placeholder"). Every other
check passes on the real vocabulary and the template manifest. With an integer cap of 33 the
graph is fully clean; with 32 it fails B5. The cap is replaced from P0 before freezing.

### Template manifest (D11)
`graphs/templates.txt`, read by `validation.load_template_ids` (naming convention: decision
0009 amendment of 2026-10-20). Prompt text is written on PILOT (§3.2, §9.4).

| Family | IDs | Needed by |
|---|---|---|
| Fixed runner IDs | `quality_v1`, `guidance_v1`, `controller_v1`, `second_read_v1`, `report_writer_v1` | seed |
| Variants | `verifier:V1`, `verifier:V2`, `verifier:V3`; `final_check:F1` … `final_check:F4` | seed (V1, F1); evolution |
| Single regions | `assess_region:<region>` × 7 | seed |
| Merges (D10) | `assess_region:lung_right+lung_left`, `assess_region:pleura+lung_right+lung_left` | evolution E9 |
| Side crops | `assess_region:lung_right:crop_right`, `assess_region:lung_left:crop_left`, `assess_region:pleura:crop_right`, `assess_region:pleura:crop_left` | evolution E10, E12 |
| Stricter retry | `<id>:strict` for each of the 13 ASSESS_REGION IDs above | seed, evolution |
| Zoom | `zoom:<concept>` for the 7 active concepts asked by the lung or pleura regions (LUNG_OPACITY, CONSOLIDATION, ATELECTASIS, EDEMA, LUNG_LESION, PNEUMOTHORAX, PLEURAL_EFFUSION); no `zoom:OTHER` | seed (4 concepts); evolution E6 |
| Probe | `probe:<concept>` for all 11 active concepts | evolution only, after O4 |

### Classifier table (D12)
`config/classifier_table.yaml`, read by `executor.runners.load_classifier_table` into
`RunnerConfig.classifier_table`: one row, label `Cardiomegaly` → `CARDIOMEGALY`, threshold
0.5, marked `DRAFT(spec§20#39)`. **The label string and the threshold are placeholders. The
threshold is not evidence-based** and is replaced when the classifier is chosen at M3 (O5).

### Build and registration
`scripts/build_seed_graph.py` builds the graph and registers it in `graphs/` as `draft`
(decision 0008). An integrity test checks that the registered file equals the builder
output byte for byte, so the graph is reviewed in the builder, not in the JSON.

## What would count against this design
- **P0 shows `budget_floor` is frequent:** optional checks are starved by the reserve.
  Remove the least-used advised option or revisit the reserve rule (O6).
- **Advised options are almost never admissible** (their conditions rarely hold): guidance
  is rarely called and arm D is effectively a checklist, so RQ2 would not test PG guidance.
  Report the guidance-call rate from P0.
- **Zooms rarely resolve anything** (their support seldom changes an entry under V1): the
  checks add cost without effect. This is evidence for evolution to prune them, not a seed
  failure.
- **P1 headroom is small:** no seed design will produce a large effect. That is a finding,
  not a design flaw.

## Open items
| # | Item | Decided by |
|---|---|---|
| O1 | Region order: ABCDE order vs devices first **[CLIN]** | Supervisor / clinician |
| O2 | Choice of triggered and advised checks, and their wording **[CLIN]** | Supervisor / clinician |
| O3 | Pleural side-crop merge, needed before evolution can split the pleura (E10) without changing report wording between arms | Researchers, before M7 |
| O4 | PROBE sampling seeded per study before evolution may add PROBE | Researchers, before M7 |
| O5 | Classifier choice and the full label → concept table, with evidence-based thresholds (§20 #39) | M3 |
| O6 | Whether the reserve rule leaves enough budget (P0 `budget_floor` rate) | After P0 |

## Alternatives considered
Listed per decision in the D1–D13 table.

## Consequences
- **P0:** set `budget.max_calls` (≥ 33 for this graph) and report the guidance-call and
  `budget_floor` rates; then B5 passes and the graph can be frozen with the vocabulary hash
  (decision 0009, `validate_and_freeze`) after M2b.
- **PILOT:** write every template in `graphs/templates.txt`.
- **Clinical review:** O1 and O2 may change the region order, the checks and the edge
  text; any change is made in the builder and the graph re-registered.
- **M3:** replace the classifier table (O5).
- **Before evolution (M7):** resolve O3 and O4.

## Sources
- Procedural Graphs (PG): Table 2 (MultiChallenge expert prior and evolution), Table 3
  (ALFWorld full-graph guidance).
- RadAgents, arXiv:2509.20490 v3, §2, §2.2, §2.3, App. A —
  https://arxiv.org/html/2509.20490v3
- Geeky Medics, *Chest X-ray interpretation: a methodical approach* —
  https://geekymedics.com/chest-x-ray-interpretation-a-methodical-approach/
- Checklist study: *Academic Radiology* 2006;13(3):296–304. Reported by AuntMinnie —
  https://www.auntminnie.com/clinical-news/article/15576563/a-checklist-good-for-grocery-shopping-but-not-for-reading-chest-x-rays;
  University of Iowa record —
  https://iro.uiowa.edu/esploro/outputs/journalArticle/Can-a-Checklist-Reduce-SOS-Errors/9984051872202771
- S02: Smit et al., CheXbert, EMNLP 2020, Table 2.

## Amendments

### 2026-10-29 — `final_check:F3` removed from the manifest
Variant F3 is removed (Spec v0.7 §5.5; V7-5; decision 0009 amendment 2026-10-29). The
manifest's variant row is `final_check:F1`, `final_check:F2`, `final_check:F4`. The seed
uses F1 and is unchanged.

### 2026-10-29 — The seed records its reserve at START
`budget.reserved_for_guaranteed` is no longer the §3.1 placeholder `"<computed>"`: the
builder writes the executor's reserve at START, **19** (7 × 2 + 1 + 1 + 3), and B5 checks
it (Spec v0.7 §3.1; V7-13; decisions 0007 and 0009, amendments 2026-10-29). The seed was
re-registered under the same ID, so its file hash changed. The call cap stays the
placeholder, and B5 still reports only that (worst case 33).

### 2026-10-29 — The seed is built against vocabulary v0.2
The builder reads vocabulary v0.2 (spec v0.7 §4.5), so the seed records
`vocabulary_version` `0.2.0-draft`; the graph is otherwise unchanged. `vocabulary_sha256`
stays null until freezing (D13; kept on 2026-10-29). The seed was re-registered under the
same ID, so its file hash changed. It still fails only the B5 placeholder cap (worst case
33), records reserve 19, and its edge text passes B8 with the v0.2 blockable terms.

### 2026-11-13 — Worst case 30, reserve 16 (spec v0.7.3 W-1)
- **The rebuild (B2.34):** the seed was rebuilt through its builder. The old file and its
  index row were deleted, and the seed was re-registered under the same ID, so its file hash
  changed.
- **What changed:** only `budget.reserved_for_guaranteed`, from 19 to 16 (7 × 2 + 1 + 0 + 1).
- **Worst case:** 33 → 30. B5 still reports only the placeholder cap, and the cap set from P0
  must be at least 30.
- **The demo and smoke caps:** 30 and 16.
- **D1's order:** the seed's region order is now also the report's section order, through
  the vocabulary's coverage list (decision 0010 amendment 2026-11-13).
- **The manifest:** `report_writer_v1`, `final_check:F2` and `final_check:F4` are removed.

**Tests:** `tests/integration/test_seed_graph.py`, `tests/integration/test_code_report.py`
(statement 3), `tests/integration/test_demo_run.py`.

### 2026-11-17 — The heart second read targets cardiomegaly; the full table (decision 0019)
- **D6:** `second_read_heart` targets `[CARDIOMEGALY]`, so the classifier reads no other concept
  at that node and V7-17 holds as v0.7.1 CC-5 states it. The seed's hash is now `8268cbb5…`.
- **D12 / O5:** the table maps one label to each of the ten active concepts the chosen weights
  cover (TorchXRayVision `densenet121-res224-all`; SUPPORT_DEVICE is not covered). The
  thresholds stay placeholders, `DRAFT(spec§20#39)`, chosen on PILOT before M3.

**Tests:** `tests/integration/test_seed_graph.py`, `tests/unit/executor/runners/test_classifier_table.py`.

### 2026-11-19 — Worst case 29, reserve 15 (researcher decision)
FINAL_CHECK makes no model call, so the seed's worst case is 29 calls and its recorded reserve
at START 15: 7 region reads of 2 calls, the verifier 1, GENERATE_REPORT 0, FINAL_CHECK 0. The
seed is rebuilt with that reserve; its hash is now `309b2f80…`. The demo and smoke caps are
29.

**Tests:** `tests/integration/test_seed_graph.py`, `test_code_report.py`.

### 2026-11-23 — Worst case 28, reserve 14 (researcher decision)
VERIFY_EVIDENCE makes no model call (decision 0010, amendment 2026-11-23), so the seed's worst
case is 28 calls and its recorded reserve at START 14: 7 region reads of 2 calls, the verifier
0, GENERATE_REPORT 0, FINAL_CHECK 0. The seed is rebuilt through its builder with that reserve;
nothing else in it changes. Its hash is now `09868c34…`. The demo and smoke caps are 28. The
P0 cap stays 29 (decision log 2026-11-23, §20 #42), which remains valid.

**Tests:** `tests/integration/test_seed_graph.py`, `test_code_report.py`, `test_demo_run.py`.

### Amendment 2026-11-24: rebuilt against vocabulary v0.3

The seed graph is rebuilt against vocabulary v0.3 (decision 0004, amendment of the same date).
Its nodes, edges and budget are unchanged: the worst case is still 28 calls and the reserve at
START is still 14. Only `vocabulary_version` changes, to `0.3.0-draft`, so the file hash
changes. The old registry row and file were removed deliberately, as the builder requires.

### Amendment 2026-11-25 (M3): `seed-v1`, the frozen seed

Spec v0.8 §3.1, §14 M3; decision 0008 (freeze workflow). After the M3 acceptance run on PILOT
(researcher decisions 2026-11-24/25), `scripts/build_seed_graph.py` builds `seed-v1` and freezes it.

- **Content.** The draft's nodes, edges, coverage list, cycle policy, reserve (14) and schema;
  only four fields differ: `graph_id` `seed-v1`, `parent_id` `seed-v0-draft`, the integer
  `budget.max_calls` 29 (spec §20 #42, decided 2026-11-23) and `vocabulary_sha256`, the frozen
  vocabulary 1.0.0's hash. This replaces D13's placeholders for the frozen seed; the draft
  stays registered, unchanged, as its parent.
- **Freezing.** `register_frozen()` registers the draft and `seed-v1`, then
  `validate_and_freeze` validates `seed-v1` with the vocabulary hash required and the
  classifier table's concepts (B9), and freezes it only with no failure and no skip. Freezing is
  irreversible; re-running the builder is a no-op.
- **Runs.** `scripts/run_pilot.py` runs `seed-v1` (decision 0018 amendment 2026-11-25).

**Tests:** `tests/integration/test_seed_graph.py` (the four differences, the validation with
the hash required, the frozen index row and lineage, an idempotent re-freeze).
