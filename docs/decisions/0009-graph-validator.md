# 0009 — Graph validator: invariants I1–I4, structural checks B1–B9

- **Date:** 2026-10-19
- **Status:** draft
- **Spec:** §3.2, §3.3, §3.4, §4.4, §5.4–5.5, §6 step 1, §7.3, §7.4, §9.3, §14 M3; §20 #10, #22; decisions 0002, 0003, 0006, 0008
- Decided by: Bilal · Reviewed by: Ali (PR #7)

## Context
§3.4 lists the invariants and structural checks every graph must pass before the gate, and
M3 asks for one hand-made violating graph per invariant and per B9. The spec leaves open
many details:
- the relation vocabulary (it names only `TRIGGERS`) and the variant IDs (only
  `V1_independent_support` is spelled out);
- the per-node call costs for B5 and how cycles count;
- the mapping from node inputs to crops;
- the content of the linter (the §7.4 DEV-overlap rule needs data this repo does not hold);
- which check fails when two of them overlap.

Decision 0008 also left freezing without validation, because `graph` cannot import
`validation`.

## Decision
**Interface** (`chestxpg.validation`; the Phase 0 signature is kept, additions only):

| Name | Purpose |
|---|---|
| `validate(graph, vocabulary, template_ids, *, require_vocabulary_hash=False, dev_texts=None) -> ValidationResult` | Runs every check and collects all failures (never stops at the first), sorted by check |
| `validate_file(path, …)` | Load errors → B1, except a GENERATE_REPORT `input` → I3 (see Q6b) |
| `validate_and_freeze(registry, graph_id, vocabulary, template_ids) -> RegistryEntry` | Freezes only on a clean result (see below) |
| `GraphValidationError(ValueError)` | Carries the full `result` |
| `ValidationResult.skipped: list[SkippedCheck(check, reason)]` | Checks that could not run |
| `ValidationResult.ok` | True only if nothing failed **and** nothing was skipped |

- `CheckFailure.location` is `node:<id>`, `edge:<source>-><target>`, or `None` for the
  whole graph.
- The result types moved to `validation/result.py`; `validator.py` re-exports them.

**Approach.** An own iterative DFS (`_paths.py`), not networkx. networkx has no type stubs,
so it would have needed a new dev dependency or ignores, and §3.4 asks for explicit path
enumeration on graphs of about 10–25 nodes.
- **Simple paths are enough.** Path checks use simple START→END paths (no node twice). For
  "every path passes X", any walk contains a simple path using a subset of its nodes.
- **Ordering is safe.** The order checks (I2, I4) cannot be broken by cycles, because B4
  rejects cycles through mandatory nodes.

**Skipping.** When the topology has no usable START→END path, I1 (path part), I2, I4 and
B5 (path count) are reported in `skipped` with a reason. They are never reported as passed.
This happens when:
- there is not exactly one START and one END;
- a node ID is duplicated;
- an edge endpoint is missing;
- no START→END path exists.

A placeholder call cap is still a B5 failure.

**Checks.**

| Check | What it enforces |
|---|---|
| I1 | `coverage_list` equals the vocabulary's region set (order not meaningful, §3.2); edges into ASSESS_REGION are unconditional; every region is assessed on every path |
| I2 | Every path reaches GENERATE_REPORT, with VERIFY_EVIDENCE after the path's last ASSESS_REGION before it (Q6a) |
| I3 | An explicit check that fires if the GENERATE_REPORT schema ever gains `input`; `validate_file` reports a report `input` in a file as I3 (Q6b) |
| I4 | Every FINAL_CHECK variant is F1–F4; every path from GENERATE_REPORT to END passes one |
| B1 | Relations and their rules, operations, inputs, ZOOM crops, PROBE k ∈ {3, 5} (§7.3 E6), verifier variants; a file that does not load (invalid JSON, unknown type or field) |
| B2 | One START and one END, unique node IDs, endpoints exist, every node reachable from START and reaching END |
| B3 | ZOOM, SECOND_READ and PROBE only on edges leaving ASSESS_REGION or DECIDE |
| B4 | `max_revisits_per_node` ≤ 1; no cycle when `allow_cycles` is false; cycle rule below |
| B5 | Worst-case walk ≤ `budget.max_calls`; a placeholder cap is a failure; the reserve is not part of B5 |
| B6 | Every condition parses with `conditions.parse`; its `e.source_node` literals are node IDs of the graph |
| B7 | `prompt_template` is in the library; `output_schema` matches the convention; `vocabulary.region_output_schema(covers, crop_side=…)` accepts the node |
| B8 | Draft linter (Q5) |
| B9 | Active concepts in conditions, ZOOM/PROBE parameters and edge text (Q6h); the vocabulary hash (Q4) |

Implementation notes:
- **B6:** `e.source_node` literals are read from the condition's syntax tree with
  `ast.parse`, which builds the tree and evaluates nothing, so the conditions interface did
  not change.
- **B4 reading of "cycles only through optional nodes":** every node on a cycle is optional,
  DECIDE or RECORD, with any number of each, and every cycle contains at least one optional
  node. So DECIDE → PROBE → DECIDE and DECIDE → ZOOM → RECORD → DECIDE are allowed (the
  natural "re-read, record, decide again" loop is not ruled out before the seed graph is
  designed). DECIDE → RECORD → DECIDE and any loop back into ASSESS_REGION are not. Each
  case has a fixture.

**`validate_and_freeze`** (closes the gap in decision 0008):
1. Loads through `registry.get()`, which verifies the file hash.
2. Validates with `require_vocabulary_hash=True`.
3. Calls `registry.freeze()` only if `result.ok`. Otherwise it raises
   `GraphValidationError` and the status stays `draft`.

`validation` imports `graph`; `graph` still never imports `validation`.

**Answers to the open questions** (as approved):

**Q1. Relations.**

| Relation | Meaning | Rule |
|---|---|---|
| `NEXT` | Unconditional successor | Must have no condition |
| `TRIGGERS` | Deterministic check that fires when its condition holds (§4.3) | Needs a condition; must leave ASSESS_REGION |
| `OPTION` | Admissible action out of a DECIDE node (§4.3 "advised") | Must leave DECIDE; may have a condition |

Operations: `vlm_query` only.

**Q2. Worst-case call costs per node visit** (B5):

| Node | Calls |
|---|---|
| START, END, RECORD | 0 |
| QUALITY_CHECK | 1 |
| ASSESS_REGION | the node's own `max_calls` (1 + 1 parse retry in §3.1) |
| DECIDE | 2 |
| ZOOM | 1 |
| SECOND_READ | 1 |
| PROBE | k |
| VERIFY_EVIDENCE | 1 |
| GENERATE_REPORT | 1 |
| FINAL_CHECK | F2 = 1, F1 = F3 = 3, F4 = 5 |

- **Final-check costs:** a regeneration re-runs the writer **and** the check
  (GENERATE_REPORT 1 + FINAL_CHECK 1). So F1 = F3 = 1 + 1×2 and F4 = 1 + 2×2. An unknown
  variant counts as the most expensive.
- **Cycles:** the worst case is the most expensive START→END walk with each node visited
  at most `1 + max_revisits_per_node` times, found by exhaustive DFS.
- **Walk limit:** more than 100,000 explored walks fails B5 instead of guessing.
- **These are worst-case upper bounds,** not the realised calls used for budget matching
  (§9.3).

**Q3. Input → crop side.**
- `full_image` → no crop; `crop:right` → right; `crop:left` → left (patient side).
- Any other input, or ZOOM crop, is B1.
- Zone crops wait for zone templates.
- Decision 0003 open item 1 (graph vs evidence input naming) stays open.

**Q4. Vocabulary hash.** `require_vocabulary_hash` defaults to `False`.

| Case | Result |
|---|---|
| `vocabulary_sha256` is `None`, not required (draft graph before M2b) | Passes B9 |
| `None`, required (always the case in `validate_and_freeze`) | B9 failure |
| A recorded hash that differs from the vocabulary file | B9 failure (always compared) |
| A vocabulary built without file bytes, graph has a hash | B9 failure: "cannot verify" |

**Q5. B8 draft linter** (`_lint.py`; the full linter is M7):
- **Scope:** edge `guidance` and `pitfalls`, at most one failure per rule per field.
- **Identifiers removed first:** all-caps tokens and tokens containing `_` are removed
  before matching, so B8 never fires on IDs (B9's job). Digits inside identifiers (`V1`)
  are not numbers.
- **Rules:**
  1. Numeric priors: numbers, percentages, spelled-out frequencies.
  2. Study-ID patterns: an ID word followed by a number, 6+ digit runs, 8+ character hex
     hashes.
  3. Presence/prevalence wording.
  4. Co-occurrence: two *different* active concepts in one sentence plus a connector word.
  5. Display names and synonyms of concepts that are neither active nor OTHER. A term that
     is also an active term is allowed (e.g. "widened mediastinum" in the real vocabulary).
  6. When `dev_texts` is given, any shared run of 8 tokens with a DEV report.
- **Not enforced:** the §7.4 allowed-template whitelist (the refiner's E5, M7).
- **Spec text passes:** a test checks that the §3.1 example's guidance and pitfalls pass
  B8 unchanged.

**Q6.**
- **a.** A path without GENERATE_REPORT fails I2; a path from the report to END without a
  whitelisted FINAL_CHECK fails I4.
- **b.** I3 cannot fire inside `validate()`, because the schema rejects a report `input`
  at load time. `validate_file` reports it as I3 at that node, strips the field and
  validates the rest of the graph. If something else also stops the file loading, it
  reports I3 and B1.
- **c.** Overlaps resolved so each fixture breaks exactly one check:
  - FINAL_CHECK variants are I4 only; VERIFY_EVIDENCE variants are B1.
  - A condition naming a non-active concept (`concept_not_active` from the parser) is B9;
    every other parse error is B6.
- **d.** Variant IDs match `^V[1-3](_[a-z0-9_]+)?$` (VERIFY_EVIDENCE) and
  `^F[1-4](_[a-z0-9_]+)?$` (FINAL_CHECK). The leading code decides the whitelist and the
  cost.
- **e.** Skipped checks are listed in `skipped`, not passed (tested).
- **f.** The coverage list is compared with the vocabulary regions as a set.
- **g.** B7 convention:
  - `prompt_template ∈ template_ids`;
  - `output_schema == "region_findings_v2:" + "+".join(covers)`;
  - `region_output_schema(covers, crop_side=…)` must succeed.
- **h.** Concept IDs in edge text:
  - an all-caps token that is a vocabulary concept but not active → B9;
  - an all-caps token with an underscore that is not a vocabulary concept, node type,
    relation, variant code or node ID → B9 ("unknown concept");
  - other all-caps tokens (ZOOM, DECIDE, V1, …) are ignored.

  `OTHER` is allowed, as in conditions (decision 0006).
- **i.** Additions to the vocab module (Ali's), in their own commit
  `feat(vocab): expose concept synonyms for the edge-text linter`:
  - `Concept.synonyms: list[str] = []`, read from the file;
  - `Vocabulary.concept_ids()`, every concept ID in file order. The linter needs inactive
    concepts' terms, and only `active_concept_ids()` existed; added with your approval
    during the linter commit.
  - **Behaviour change:** `Vocabulary.concept()` now returns a copy, so a caller cannot
    change the vocabulary through the returned `synonyms` list.
- **j.** This record carries the "Decided by / Reviewed by" line; other records are
  unchanged.

**Fixtures and tests.**
- **Fixture vocabulary:** `tests/fixtures/vocab/validator.yaml`. It has four regions; the
  pleura-like region allows right, left and bilateral, so a side split is valid. It has one
  concept of each inactive status, with synonyms.
- **Template library:** `tests/fixtures/graphs/templates.txt`.
- **Fixture builder:** `tests/fixtures/graphs/build_fixtures.py` generates every graph
  fixture below (all except `valid/spec_3_1_example.json`, the verbatim §3.1 copy).
  - **Reviewable:** it writes the backbone once. Each other fixture is one named function,
    "backbone + one change", whose docstring says what it breaks; † marks the §4.4
    rejected-change rows. Review the builder, not the 12,000 lines of JSON.
  - **No hand-copied hashes:** the vocabulary hash is computed from `validator.yaml` at build
    time.
  - **Regenerate** after editing the builder or the vocabulary:
    `uv run python tests/fixtures/graphs/build_fixtures.py`.
  - **Drift check** (integrity, `test_fixture_builder.py`): the builder is run into a temp
    directory and the output must be byte-identical to the committed fixtures, with the same
    file set. A stale or hand-edited fixture fails the test; a second test checks that every
    invalid fixture's builder function is documented.
- **Valid graphs** (`tests/fixtures/graphs/valid/`): 8 graphs: the backbone, the six §4.4
  allowed changes, and the DECIDE → ZOOM → RECORD → DECIDE loop (B4). Each validates clean
  with and without the hash requirement.
- **Invalid graphs** (`tests/fixtures/graphs/invalid/<check>_<case>.json`): 43 fixtures,
  each breaking exactly one check, including every §4.4 rejected change. Added in
  review: `I1_conditional_edge` (the unconditional-edge rule alone; `I1_conditional_assess`
  also breaks path coverage, so removing the rule went unnoticed) and
  `B9_unknown_concept_in_condition` (the §4.4 row is a concept *not in the vocabulary*;
  the inactive-concept fixture stays).
- **Meta-test** (integrity): every `CheckId` has a fixture, and each fixture fails its named
  check and no other.
- **§3.1 example:** against the real vocabulary it fails exactly {B2, B5}, with I1, I2 and
  I4 skipped.

**DRAFT markers introduced** (all in `validation/_rules.py`):

| Marker | Assumption |
|---|---|
| `spec§3.4 B1` | Relations `NEXT` / `TRIGGERS` / `OPTION` and their rules |
| `spec§3.4 B1` | Operations: `vlm_query` only |
| `spec§3.2` | Input names `full_image`, `crop:right`, `crop:left` and their crop sides |
| `spec§20#22` | Variant ID patterns V1–V3 and F1–F4, with an optional suffix |
| `spec§3.4 B4` | Cycle rule: cycle nodes are optional, DECIDE or RECORD (any mix); every cycle has an optional node |
| `spec§3.2` | B7 output-schema ID convention `region_findings_v2:<covers joined by +>` |
| `spec§3.4 B5` | Per-node worst-case call costs and the final-check regeneration cost |
| `spec§7.4` | Numeric-prior patterns |
| `spec§7.4` | Study-ID patterns |
| `spec§7.4` | Presence/prevalence phrases |
| `spec§7.4` | Co-occurrence connectors |
| `spec§7.4` | DEV overlap of 8 tokens |

## Alternatives considered
- **networkx for paths and cycles** — no type stubs (would need `types-networkx` or
  ignores); the graphs are small enough for an own DFS.
- **Report path invariants as failed when START/END are missing** — every B2 fixture would
  also fail I1, I2 and I4, so no fixture could break exactly one check. Skipping states
  "not evaluated" instead.
- **Final check cost of one call per regeneration** (F1 = 2, F4 = 3) — undercounts, since
  a regeneration re-runs both the writer and the check; B5 must be an upper bound.
- **A bare all-caps regex for concept IDs in edge text** — would flag ordinary
  identifiers (ZOOM, DECIDE, TRIGGERS, V1).
- **Reading inactive concepts from the vocabulary's private data** — breaks module
  boundaries; an explicit `concept_ids()` was added instead.
- **Enforcing the §7.4 allowed-template whitelist in B8** — the §3.1 example's own edge
  text does not follow it literally; it is the refiner's grammar (E5).

## Consequences
- **Pre-registration (§20 #10, #22):** freeze the relation set, variant whitelist and
  linter lists, drop their markers and set this record to final.
- **P0:** set the integer call cap; until then B5 fails every graph with a placeholder cap,
  and `freeze()` refuses it.
- **M3 template library:**
  - must contain a template for every (covers, input) the grammar allows (E9, E10, E12)
    under the B7 convention, or the convention changes here;
  - ZOOM/PROBE templates follow decision 0003 item 7.
- **M7:**
  - full linter: the allowed-template whitelist, a radiology lexicon beyond the
    vocabulary's terms, the DEV overlap fed with real DEV texts;
  - the refiner runs `validate()` on every candidate (§7.1) and stores failing check IDs in
    rejection memory.
- **Seed graph (Phase 2):** must pass `validate_and_freeze` with the frozen vocabulary.
  Its `coverage_list`, inputs, templates and output-schema IDs follow the conventions above.
- **Decision 0003 open item 1** (input naming) remains open; the Q3 mapping applies to graph
  inputs only.
- **Ali (vocab owner):** review `Concept.synonyms`, `Vocabulary.concept_ids()` and the
  copying `concept()`.

## Amendments

### 2026-10-19 — DECIDE continuation and triggered side trips (with decision 0007)
**Problem.** The relation rules let a DECIDE node's mandatory continuation be an `OPTION`
edge, so with several `OPTION` edges nothing in the graph said which one is `proceed`.
And §4.3 says TRIGGERS edges "fire deterministically when their condition holds": every
true trigger fires, so each triggered node needs a defined way back into the walk.

**Decision** (new B1 rules, `validation/_structure.py`; `_rules.py` relation comment):
- **A DECIDE node has exactly one `NEXT` edge**, which is its `proceed`.
- **`OPTION` and `TRIGGERS` edges lead only to optional nodes** (ZOOM, SECOND_READ, PROBE).
- **A triggered check is a side trip:** the TRIGGERS target's only out-edge is one `NEXT`
  edge to the triggering ASSESS_REGION node's `NEXT` target. The executor runs every true
  trigger in edge order, then continues there (decision 0007).
- **Overlap:** a condition on a `NEXT` edge into ASSESS_REGION is reported as I1 (its
  unconditional-edge rule, as §4.4 attributes it), not also as B1.

**Fixtures** (builder):
- DECIDE continuations in the backbone and in the variants are `NEXT` edges.
- Reworked so each still breaks exactly one check:
  - `I1_conditional_assess`: the bypass now runs through an advised ZOOM;
  - `B2_dead_end`: an advised ZOOM with no out-edge;
  - `B4_cycle_through_mandatory`: the PROBE returns to the pleura read.
- New B1 fixtures: `B1_decide_two_next`, `B1_option_to_mandatory`, `B1_trigger_to_mandatory`,
  `B1_trigger_without_return`.
- Removed `B4_cycle_without_optional_node`. A cycle of DECIDE and RECORD only now needs a
  DECIDE edge to a non-optional node besides its one `NEXT`, which is B1, so it cannot
  break exactly one check. The B4 rule stays and is unit-tested on such a graph
  (`test_cycle_of_decide_and_record_only_fails_b4`, which fails if the rule is removed).
- Now 9 valid and 46 invalid fixture files (45 built changes + `B1_invalid_json`).

**Consequences.** The seed graph and every evolved graph write each DECIDE continuation as
`NEXT`. The edit grammar (§7.3: E1 add an optional node, E3 trigger vs advise) must produce
triggered nodes that return to the ASSESS_REGION node's `NEXT` target.

### 2026-10-20 — DECIDE costs calls only when it has an OPTION edge
**Problem.** The Q2 table counts every DECIDE visit as 2 calls (guidance LLM + controller).
A DECIDE node without an `OPTION` edge can only `proceed`, and the executor makes no call
when `proceed` is the only admissible action (§4.3; decision 0007). B5 therefore added 2
phantom calls per such node. For a graph with a DECIDE after every region, most without
options, that could fail B5 against a realistic P0 cap.

**Decision** (`validation/_budget.py`, shared with the executor):
- **DECIDE = 2 calls if it has at least one `OPTION` edge, else 0.** All other Q2 rows are
  unchanged.
- `worst_case_node_calls(node, *, has_option_edge)` takes the flag as a required keyword,
  so no caller gets the old cost by default. The validator and the executor's cost table
  (`GraphView.cost`) both derive it from the graph's edges.
- The executor reserve (Q1, decision 0007) counts only invariant-guaranteed nodes and is
  unchanged.

**Tests.** The B5 boundary tests now expect backbone 22 (was 28), F2 20, F3 22, F4 24,
PROBE k = 5 24, `max_calls` 4 24, `merged_lungs` 20 (was 24) and `split_pleura` 24
(was 32). New tests: adding an `OPTION` edge to a DECIDE raises the worst case by its 2
calls per visit; `worst_case_node_calls` returns 0 / 2; the executor's cost table agrees.

### 2026-10-20 — B5 counts every triggered side trip
**Problem.** The B5 walk treated every out-edge as an alternative branch, so it went
through at most one TRIGGERS target of an ASSESS_REGION node. The executor fires every
TRIGGERS edge whose condition holds, in edge order, and then continues at the node's
`NEXT` target (§4.3; decision 0007; the side-trip rule in the amendment above). B5
therefore underestimated any graph with several triggers on one node: with four triggered
ZOOMs on one ASSESS_REGION node it counted one call where up to four can be made.

**Decision** (`validation/_budget.py`):
- **When the walk enters an ASSESS_REGION node, it adds the cost of all of that node's
  TRIGGERS targets and does not branch into them.** The walk continues along the node's
  other edges. B1 makes each triggered node return to the ASSESS_REGION node's `NEXT`
  target, so the folded cost is the cost of the real execution.
- TRIGGERS edges that leave any other node type (a B1 failure) stay ordinary walk edges.
- The Q2 per-node costs are unchanged.

**Tests.** The backbone with 1, 2 and 4 triggered ZOOMs on `assess_lung_right` has worst
case 21 + n (cap at the worst case passes, one below fails).

### 2026-10-20 — Template naming convention and the template manifest
**Problem.** Rule g (B7) requires `prompt_template ∈ template_ids` and fixes the
output-schema ID, but did not say how template IDs are spelled or where the library lives.
The seed graph and the evolution edits (§7.3 E6, E9, E10, E12) need one fixed list.

**Decision** (part of the B7 rule):
- **ASSESS_REGION:** `assess_region:<covers joined by +>` on the full image, e.g.
  `assess_region:pleura`, `assess_region:lung_right+lung_left`. On a side crop the input
  is appended as `:crop_<side>`, e.g. `assess_region:pleura:crop_right` (the spelling the
  test fixtures already use).
- **Stricter retry:** `<id>:strict`, for ASSESS_REGION templates only (decision 0010).
- **ZOOM / PROBE:** `zoom:<concept>`, `probe:<concept>` (decision 0003 item 7, 0010).
- **Fixed runner IDs:** `quality_v1`, `guidance_v1`, `controller_v1`, `second_read_v1`,
  `report_writer_v1`; variant IDs `verifier:<V code>` and `final_check:<F code>`.
- **Manifest:** `graphs/templates.txt`, next to the graph registry, one ID per line, `#`
  comments. `validation.load_template_ids(path)` reads it (duplicates, IDs with
  whitespace and an empty manifest are errors) and is what callers pass to `validate` /
  `validate_and_freeze` as `template_ids`. `DEFAULT_TEMPLATE_MANIFEST` is its path relative
  to the repository root. The file is `.txt`, so the registry and the CI render loop never
  read it as a graph.
- **Contents** (approved list, decision 0012): the 7 single-region templates; the merges
  `lung_right+lung_left` and `pleura+lung_right+lung_left`; the side crops
  `lung_right:crop_right`, `lung_left:crop_left`, `pleura:crop_right`,
  `pleura:crop_left`; `:strict` for each of those 13; `zoom:<concept>` for the 7 active
  concepts asked by the lung or pleura regions (no `zoom:OTHER`); `probe:<concept>` for
  all 11 active concepts; the fixed runner IDs; `verifier:V1`–`V3`; `final_check:F1`–`F4`.
- B7 still checks only ASSESS_REGION `prompt_template`; the other IDs are listed so that
  PILOT writes every template the executor can request.

**Tests** (`test_templates.py`): the loader's parsing and errors; the committed manifest
equals the approved list derived from the real vocabulary and the runner constants
(integrity); every ASSESS_REGION ID names covers and an input the vocabulary accepts.

**Test fixtures** keep their own library (`tests/fixtures/graphs/templates.txt`).

### 2026-10-29 — One NEXT edge per node, `max_calls` 2, own-template rule (V7-3)
**Problem** (Spec v0.7 §3.4 B1, B7; V7-3). Three graphs validated that could not run as
validated:
- a non-DECIDE node with two unconditional `NEXT` edges passed, and the executor then
  raised `ExecutorError` when it reached the node;
- ASSESS_REGION `max_calls` was unbounded, so a graph could change the number of stricter
  retries, which the spec fixes as part of the shared procedure (§3.2, §9.2);
- B7 accepted any template of the library, so `assess_heart` could use
  `assess_region:pleura` and ask the pleura's question set while appearing valid.

**Decision** (`validation/_structure.py`, `validation/_rules.py`):
- **B1: every node except END has exactly one `NEXT` edge.** It replaces the DECIDE-only
  rule of the 2026-10-19 amendment, whose DECIDE message ("(proceed)") is kept.
- **B1: ASSESS_REGION `max_calls` = 2** (`ASSESS_MAX_CALLS`): one call and one stricter
  retry. B5 still costs the node by its own `max_calls`.
- **B7: the template names the node's own covers and input:**
  `assess_region:<covers joined by +>` on the full image, with `:crop_<side>` appended on
  a side crop (the naming convention of the 2026-10-20 amendment, now a check). A
  `:strict` ID is the runner's retry and is never a node's own template. The check is
  separate from "in the library": a template that is neither gets two B7 failures, the
  second naming the expected ID. An unknown input is B1 and skips the naming check.

**Fixtures** (builder):
- New: `B1_two_next_edges` (START also goes straight to the right lung),
  `B1_assess_max_calls_not_two` (`assess_heart.max_calls` = 3) and
  `B7_template_of_other_region` (`assess_heart` with `assess_region:pleura`).
- Reworked so each still breaks B2 only: `B2_dead_end` is now an advised ZOOM whose `NEXT`
  enters a DECIDE that only leads back to it (with one `NEXT` per node a dead end is a
  closed loop); `B2_missing_end` removes the END node but keeps the final check's edge,
  which now dangles.
- Now 9 valid and 49 invalid fixture files.

**Consequences.** The §3.1 example (a partial graph) also fails B1: its DECIDE and
VERIFY_EVIDENCE nodes have no `NEXT` edge. The seed graph is unchanged and still fails
only the B5 placeholder cap.

### 2026-10-29 — Final-check variant F3 removed (V7-5)
**Problem** (Spec v0.7 §3.2, §3.4 I4, §5.5; V7-5). F3 ("F1 without the laterality
check") behaved exactly like F1: every laterality failure is also a traceability failure,
so only the recorded `laterality` field differed. An E8 edit to F3 could change nothing,
only spend a refiner round or pass the gate by noise.

**Decision** (`validation/_rules.py`, `validation/_invariants.py`, `graphs/templates.txt`):
- **I4 whitelist: F1, F2, F4.** `FINAL_CHECK_VARIANT` is `^F[124](_[a-z0-9_]+)?$`; a graph
  using `F3` (with or without a suffix) fails I4 at its FINAL_CHECK node and on its paths.
- **Cost table:** F2 = 1, F1 = 3, F4 = 5. An F3 node now counts as an unknown variant
  (the most expensive, 5), which I4 rejects anyway.
- **Manifest:** `final_check:F3` removed; the template rows of the 2026-10-20 amendment
  read `final_check:F1`, `F2`, `F4`.

**Fixtures:** new invalid fixture `I4_removed_variant_f3` (the backbone's final check set
to `F3_no_laterality`); now 9 valid and 50 invalid fixture files.

### 2026-10-29 — B5 checks the recorded reserve at START (V7-13)
**Problem** (Spec v0.7 §3.1; V7-13). `budget.reserved_for_guaranteed` was never compared
with anything ("the reserve is not part of B5", Q2 table), so a graph could carry any
number, or the §3.1 placeholder.

**Decision** (`validation/_budget.py`; the spec names neither the check nor the
placeholder rule, both decided on 2026-10-29):
- **B5 also requires `reserved_for_guaranteed` = the reserve at START**, computed with the
  executor's rule (decision 0007 Q1, amendment 2026-10-29) from this file's cost table.
  The message names both numbers: `reserved_for_guaranteed is 12; the reserve at START is
  13 calls`.
- **A placeholder reserve fails B5, draft or not**, as a placeholder cap does. Without a
  START->END path the reserve is not computed; only a placeholder is then reported.
- The node-cost table is unchanged. An unknown final-check variant still costs the most
  (5), so it moves the computed reserve as well as failing I4.

**Fixtures** (builder): the builder writes the reserve at START into every fixture (the
backbone holds 13; a graph the executor cannot build keeps the backbone's), unless the
change sets the field. New invalid fixtures `B5_reserve_differs` (12) and
`B5_placeholder_reserve` (`"<computed>"`); now 9 valid and 52 invalid fixture files.

**Consequences.** Any later graph writer (the M7 operation applier) must write the
reserve at START, or every candidate whose edit changes a guaranteed node's cost fails B5.

### 2026-10-29 — B8 blocks blockable terms of excluded and derived concepts
**Problem** (Spec v0.7 §7.4, §4.5; v0.7.2 V72-3; V7-9). B8 blocked the display names and
synonyms of non-active concepts, but the excluded and derived concepts (PNEUMONIA,
NO_FINDING) have neither, so edge text could name them freely. With free edge text
(V72-3) the linter is the only control on edge text. The vocabulary's optional
`blockable_terms` (decision 0004 amendment 2026-10-29) list their terms.

**Decision** (`validation/_lint.py`, `validation/_rules.py`):
- **B8 fails edge `guidance` or `pitfalls` that contains a blockable term of an excluded
  or derived concept** (`BLOCKABLE_STATUSES`), as a whole word or phrase in any case,
  after identifier tokens are removed (as for the other B8 rules). One message per text,
  naming the longest matching term and its concept: `term 'chest infection' of excluded or
  derived concept CHEST_INFECTION`.
- Blockable terms are blocked even if an active concept shares them. A vocabulary that
  lists such a term would be inconsistent; the loader does not check this.
- `lint_blockable_terms(vocabulary)` (term → concept ID) is exported. The OTHER check
  (decision 0010 amendment 2026-10-29) reads the same table, so edge text and OTHER text
  block the same terms. Negation cues stay an OTHER-only rule.
- With vocabulary v0.1 the table is empty, so the seed is unchanged.

**Fixtures:** new invalid fixture `B8_blockable_term` (CHEST_INFECTION's term "infection"
in the backbone's ZOOM guidance); now 9 valid and 53 invalid fixture files.

**Tests** (`tests/unit/validation/test_validator.py`): guidance and pitfalls cases on the
fixture vocabulary; a term inside another word still passes.

### 2026-10-29 — Blockable terms from vocabulary v0.2
With vocabulary v0.2 (spec v0.7 §4.5, V7-9) the B8 blockable-term table holds 11 terms
(PNEUMONIA 3, NO_FINDING 8). The seed's edge text passes B8 and B9 with them.

### 2026-11-10 — The arm template manifest (decision 0017)
- **The arms' templates:** arms A and B use templates no graph may use. They are listed in
  `graphs/arm_templates.txt`, next to `graphs/templates.txt`, with arm B's IDs marked
  `provisional`. B7 still reads `graphs/templates.txt` only, so no graph node can name an
  arm's template; `load_arm_template_ids` reads the arm manifest.
- **`second_read_v1`:** it stays in `graphs/templates.txt` and names the second-read
  classifier, a tool without a prompt.

**Tests:** `tests/unit/validation/test_templates.py`.

### 2026-11-13 — Costs and the I4 whitelist (spec v0.7.3 W-1)
- **Cost table (B2.34):**
  - GENERATE_REPORT costs 0 calls (was 1) and FINAL_CHECK F1 costs 1 (was 3).
  - The F2 (1) and F4 (5) rows are gone.
  - An unknown variant still costs the most, now 1.
- **I4:** the whitelist is F1 alone. F2 and F4 are retired: with the report rendered in code,
  a regeneration reproduces it, so both behaved exactly like F1 (§2.2, §2.4), as F3 did under
  V7-5. The message reads "not in the whitelist F1". `VARIANT_CODES` is V1–V3 and F1.
- **Fixtures:**
  - The valid `final_check_f2` fixture is gone, with its viz golden file.
  - New invalid fixtures `I4_removed_variant_f2` and `I4_removed_variant_f4`.
  - The builder rewrote every fixture's reserve: the backbone's goes from 13 to 10, and its
    worst case from 22 to 19. `B5_cap_too_low` now caps at 18.
- **E8 (switch the final-check variant) is empty** (§2.4). No edit library is built yet;
  recorded here for M7.

**Tests:** `tests/unit/validation/test_validator.py`, `test_templates.py`,
`tests/unit/webapi/test_graphs.py`, `test_helpers.py`,
`tests/integration/test_code_report.py` (statement 4).

### 2026-11-13 — I4: no FINAL_CHECK before the report (researcher decision)
- **The rule:** on every START->END path, every FINAL_CHECK comes after a GENERATE_REPORT. A
  FINAL_CHECK before it has no report to check. Since spec v0.7.3 W-1 there is no template
  fallback for that case, so the validator refuses it rather than the run failing.
- **Part of I4:** it is reported as I4, next to I4's whitelist and its "whitelisted
  FINAL_CHECK after the report" path rule.
  - One failure per offending node, located at it, with the first path that shows it.
  - A path without any GENERATE_REPORT fails I2 as before, and now also I4 for each
    FINAL_CHECK on it.
- **Fixture:** `I4_final_check_before_report`, the backbone with a second FINAL_CHECK between
  the verifier and the report. The one after the report stays, so only the new rule fails.
- **The runner's guard stays:** a FINAL_CHECK without a report still raises, for an
  unvalidated graph (decision 0010 amendment 2026-11-13).

**Tests:** `tests/unit/validation/test_validator.py`, `test_fixtures.py`.

### 2026-11-17 — B9 checks SECOND_READ targets (decision 0019; researcher decision)
- **B9** checks each SECOND_READ: at least one target, none twice, each active, each covered
  by the classifier table, and each asked by a region of every ASSESS_REGION node it hangs off
  (the TRIGGERS source, or for an OPTION, each ASSESS_REGION whose NEXT edge enters the DECIDE).
- **The table:** `validate`, `validate_file` and `validate_and_freeze` take
  `classifier_concepts`. Without it, a graph with a SECOND_READ has B9 reported as skipped
  (not ok); other graphs are unaffected.
- **ZOOM and PROBE** have no position check yet (open).
- **Fixtures:** `valid/second_read_heart.json`; `invalid/B9_second_read_without_concepts`,
  `B9_inactive_second_read_concept`, `B9_second_read_concept_not_in_classifier_table`,
  `B9_second_read_concept_not_asked_where_it_hangs_off`, validated with the fixture table
  `tests/fixtures/graphs/classifier_table.yaml`.

**Tests:** `tests/unit/validation/test_second_read.py`, `test_fixtures.py`.

### 2026-11-19 — FINAL_CHECK costs no call in B5 (researcher decision)
`FINAL_CHECK_CALLS` is `{"F1": 0}`: the final check makes no model call. The seed's worst case
falls from 30 to 29 calls and its reserve at START from 16 to 15. The backbone fixture's worst
case falls from 19 to 18 and its reserve from 10 to 9. Every fixture's reserve is rebuilt, and
`B5_cap_too_low` now sets the cap 17.

**Tests:** `tests/unit/validation/test_validator.py`, `test_fixtures.py`,
`tests/unit/executor/test_budget_failures.py`, `test_loop.py`.

### 2026-11-23 — VERIFY_EVIDENCE costs no call in B5 (researcher decision)
`FIXED_CALLS[VERIFY_EVIDENCE]` is 0: the verifier makes no model call (decision 0010,
amendment 2026-11-23). The seed's worst case falls from 29 to 28 calls and its reserve at START
from 15 to 14. The backbone fixture's worst case falls from 18 to 17 and its reserve from 9 to
8. Every fixture's reserve is rebuilt, and `B5_cap_too_low` now sets the cap 16. VERIFY_EVIDENCE
stays a guaranteed node (I2); it simply reserves nothing.

**Tests:** `tests/unit/validation/test_validator.py`, `test_fixtures.py`,
`tests/unit/executor/test_budget_failures.py`, `test_loop.py`,
`tests/unit/webapi/test_helpers.py`, `test_graphs.py`.
