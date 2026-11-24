# 0007 — Executor core: control loop, DECIDE two-step, budget reserve, failure handling

- **Date:** 2026-10-19
- **Status:** draft
- **Spec:** §3.1, §3.2, §3.4 "Runtime counterpart", §4.2, §4.3, §5.1, §5.2, §9.2, §9.3, §12.3; §20 #7; decisions 0001–0006, 0008, 0009
- Decided by: Ali · Reviewed by: (pending)

## Context
Module 7a implements `execute()` as the control loop only. Node behaviour (ASSESS_REGION
parsing, verifier, writer, final check) is 7b; here runners are injected and tests use
scripted fakes. The spec leaves open how the reserve for guaranteed steps is computed,
what happens when several triggers hold, how a timeout is detected without real models,
and which phrases make guidance advice "assert a finding". The Phase 0 interface had no
way to pass runners, no place to log a `FailureCode`, and no access to the 0009 cost
table outside `validation`.

## Decision
**Interface** (`chestxpg.executor`; Phase 0 names kept, additions only):
- `execute(graph, study, *, vocabulary, backends, tracer, runners=None, config=None) -> State`.
  `runners=None` raises `NotImplementedError` (real runners are 7b).
- `NodeRunners(factories: Mapping[NodeType, RunnerFactory], forced_template: ForcedTemplate)`.
  The executor runs START, END and DECIDE itself; every other node type in the graph
  needs a factory, else `GraphNotRunnableError` before any call.
- `RunnerFactory = Callable[[NodeContext], NodeRunner]`; `NodeRunner.run(state) ->
  (State, Outcome)` is unchanged (§4.2). A factory is called once per node visit.
- `NodeContext` gives a runner its node, graph, vocabulary, backends, study, step and
  `calls_remaining()`. The runner reports **every** model call (incl. parse retries) with
  `log_call(...)` and node-level §5.2 failures (e.g. `concept_unmapped`) with
  `report_failure(code, detail)`. The executor counts, traces and charges them.
- `ForcedTemplate.write(state) -> State`: the §5.2 code template report (no calls; 7b).
- `ExecutorConfig(run_id="run", time_limit_s=None, clock=time.monotonic)`.
- Errors: `GraphNotRunnableError(ValueError)` (refused before any call),
  `ExecutorError(RuntimeError)` and `ExecutorTimeout(ExecutorError)` (system failures).
- The Phase 0 types moved to `executor/interface.py` (to avoid an import cycle);
  `executor.executor` and `chestxpg.executor` still export them.
- **State (additive):** `State.failures: list[FailureRecord(step, node_id, code, detail)]`.
  `PathStep` carries only an `Outcome` and the tracer has no failure record, so §5.2
  "Logged as" codes live in the state and reach the per-study log through `final_state`.
- **Executor-owned state fields:** `path`, `budget` and `failures` are set by the
  executor after every node and overwrite whatever a runner returned.

**Amendment to decision 0002 (dependency direction).** `executor` imports `validation`,
which now also exports `NEXT`, `TRIGGERS`, `OPTION`, `RELATIONS`, `OPTIONAL_TYPES` and
`worst_case_node_calls` (the 0009 B5 cost table). One cost table serves B5 and the
reserve. No cycle: `validation` does not import `executor`.

**Fakes** live in `tests/fakes/` (scripted guidance and controller, scripted runners, a
forced-template fake, an in-memory tracer), not in `src/`: the Phase 0 `Stub*` classes
stay plain protocol stubs, and test behaviour stays out of the package.

**Run setup.**
- Refuse a graph whose `budget.max_calls` or `budget.reserved_for_guaranteed` is a
  placeholder (decisions 0008, 0009), a missing runner, or an edge condition that does not
  parse (`GraphNotRunnableError`, nothing traced).
- Initial state: study fields (`run` iff arm F, decision 0003), `graph_id`, the graph's
  `vocabulary_version`, and **every coverage-list region `pending`** before any condition
  is evaluated (decision 0006).

**Transitions (relations per 0009 and its amendment).**
- **Every true trigger fires (Q2),** as §4.3 says ("TRIGGERS edges … fire deterministically
  when their condition holds"). After a node, every TRIGGERS edge whose condition holds
  runs its target as a **side trip**, in file order. Each trip is subject to the revisit
  cap and the reserve. The walk then continues at the node's single `NEXT` target, which
  is where the triggered nodes return (B1, 0009 amendment).
- Trigger conditions are read **once**, on the state right after the triggering node, so
  triggers react to that read and not to each other's results.
- Edge order matters only under budget pressure: an earlier trip can use up the free
  calls a later one needed. That trip is then refused and logged as `budget_floor`, so it
  is never dropped silently.
- Conditions are evaluated with `conditions.evaluate(..., budget=graph.budget)`. A
  `ConditionError` is a system failure, never `false` (decision 0006).
- **Revisit cap:** a node may be entered `1 + max_revisits_per_node` times. An optional
  action is admissible only if its target can be entered **and** the DECIDE node can be
  entered again (so the loop back can return). Entering a mandatory node past the cap is
  an `ExecutorError`.
- At END the executor stores `derive_study_normal(state, vocab=...)` in `state.derived`
  (decision 0005).

**DECIDE (§4.3 PG two-step).**
- **Continuation and options (Q6a):** `proceed` is the DECIDE node's one `NEXT` edge; its
  `OPTION` edges are the optional actions, all to ZOOM, SECOND_READ or PROBE (B1, 0009
  amendment). Action IDs are target node IDs.
- **Admissible** = optional actions whose condition holds, that pass the revisit rule and
  fit the non-reserved budget, plus `proceed`.
- Only `proceed` → no model calls. Otherwise exactly one guidance call and one controller
  call:
  - guidance sees the state summary (§5.1), the last 3 path steps (w = 3) and the 2-hop
    outgoing subgraph's edge text grouped by hop, without relation labels (h = 2);
  - the controller sees the summary, the (possibly empty) advice, the non-reserved
    budget and the admissible set, never the graph.
- **Suggested action:** the last line `Suggested action: <id|none>`; `none` → no suggestion.
- **Adherence** = chosen == suggested; `None` without a suggestion.
- **Guidance failure** (the call raises) → empty advice, `guidance_fail`; the call still
  counts and is traced with status `error`.
- **Advice asserting a finding** → discarded, `advice_discarded`; the controller gets empty
  advice; the raw advice is still in the decision log (`discarded = true`, no suggestion).
  A sentence asserts a finding when it holds an active concept's display name or synonym
  **and** an assertion phrase, or "no <term>" (**Q4**, draft list below).
- **Invalid choice** → `proceed`, `invalid_choice`. A controller that raises is treated the
  same (the call counts, status `error`).
- **Per-decision log** for every DECIDE visit, including `proceed`-only ones (then no
  guidance hash and empty advice).

**Budget (§3.1, §5.2, §9.3).**
- **Every model call counts:** runner calls (incl. parse retries), guidance and
  controller calls, failed calls included. `state.budget.calls_used` and tokens come
  from the executor's ledger.
- **Reserve (Q1):** for a node, the worst-case calls (0009 table) of the
  invariant-guaranteed nodes still ahead, from that node (inclusive) to END, maximised over
  simple paths. Guaranteed nodes are those I1–I4 require on every path: ASSESS_REGION,
  VERIFY_EVIDENCE, GENERATE_REPORT, FINAL_CHECK (QUALITY_CHECK is not protected, §3.2).
  The reserve is recomputed at every step and recorded in `state.budget.calls_reserved`.
  The graph's static `reserved_for_guaranteed` must be an integer (no placeholder) but is
  not used for admissibility (Q6f).
- **Admissibility at the reserve (`budget_floor`):** an optional action fits if its worst
  case (+ 2 DECIDE calls for an advised action) ≤ calls remaining − reserve from the
  continuation. A refused action whose condition held is logged as `budget_floor`; the same
  rule applies to triggered checks.
- **Exhaustion:** before a node runs, if its worst case exceeds the calls remaining, or a
  runner returns `budget_exhausted`: before the report, `forced_template.write()` writes
  the report and `forced_template` is logged; after the report, the run stops with it.

**§5.2, row by row.**

| Row | Code path | Logged as |
|---|---|---|
| Unparsable output | Runner retries once (7b) and returns `parse_fail`; for ASSESS_REGION the executor applies `mark_not_assessed` (covers' question sets) | `parse_fail` |
| Concept outside the schema | Runner does synonym → OTHER → drop (7b) and calls `ctx.report_failure` | `concept_unmapped` |
| Refusal / empty | Runner returns `refused`; handled like unparsable | `refused` |
| Inadmissible controller choice | `proceed` | `invalid_choice` |
| Guidance fails / advice asserts findings | Controller runs with empty advice | `guidance_fail` / `advice_discarded` |
| Budget at the reserve | Optional action inadmissible | `budget_floor` |
| Budget exhausted before report | Forced template report | `forced_template` |
| Executor error / timeout | Any exception in an attempt (incl. `ConditionError`, `ExecutorError`, a runner exception, outcome `error`, timeout) → rerun the study once from a fresh state; if that also fails, an empty report | `system_fail` |

- After two failed attempts the state is the last attempt's, with an empty report
  (`text=""`), no `study_normal`, and one `system_fail` record per attempt.
- A study **recovered** by the rerun keeps its report and gets one `system_fail` record
  ("…; rerun"), so failure rates count it. A study failed for good is recognised by the
  empty report.
- Calls of a failed attempt were made, so they are traced and counted in the per-study
  totals (§9.3 realised calls).

**Q3. Empty reply = `refused` (agreed with Bilal on PR #4; implemented in 7b).** A
structurally empty `region_findings_v2` reply (no findings, no yes/no answers) from a node
that covers at least one region with yes/no questions is a refusal: the runner retries
once and then returns `refused`. From a node whose regions have no yes/no questions,
an empty reply is a valid "nothing found".

**Q5. Timeout.** Cooperative: `ExecutorConfig.time_limit_s` with an injectable `clock`,
checked after every node. Exceeding it raises `ExecutorTimeout` → `system_fail` path. A
model call that hangs cannot be interrupted this way; a hard timeout (thread or process)
around backend calls is Phase 2.

**Q6. Spec text vs decisions 0001–0009.**
- **a.** §4.3 "admissible = out-edges with true condition … + `proceed`": in 0009's first
  graphs the mandatory continuation out of a DECIDE node was itself an `OPTION` edge, so
  nothing structural said which edge was `proceed`. **Resolved in the relation rules**
  (0009 amendment): exactly one `NEXT` edge per DECIDE node is `proceed`, and `OPTION`
  edges lead only to optional nodes.
- **b.** §4.3 pseudo-code returns `s.report`; `execute` returns the final `State`
  (decision 0003).
- **c.** §4.3 calls `s.summary()`; the executor builds the `StateSummary` (decision 0002).
- **d.** §4.3 arm B passes tool descriptions instead of a subgraph; `GuidanceContext`
  supports it, but 7a sends the subgraph only (arm B is not run yet).
- **e.** §3.1 `"reserved_for_guaranteed": <computed>` vs decisions 0008/0009, which require
  an integer: the field must be an integer, the executor computes the reserve itself.
- **f.** §5.2 "Unparsable output: then … the region `not_assessed`" is applied by the
  executor for ASSESS_REGION; for other node types a parse failure is logged only.
- No other conflicts found.

**Q7. The writer negative rule (decision 0005 Consequences) is a 7b requirement:** the
unsided negative "No {display}." only if every region whose yes/no list includes the
concept answered `absent` and no entry for it anywhere is `present_*` or `indeterminate`;
once per concept; otherwise no negative.

**DRAFT markers introduced.**

| Marker | Location | Assumption |
|---|---|---|
| `spec§3.1` | `executor/_graph.py` `GUARANTEED_TYPES` | the reserve protects ASSESS_REGION, VERIFY_EVIDENCE, GENERATE_REPORT, FINAL_CHECK |
| `spec§4.3` | `executor/_graph.py` `subgraph_hops` | edge text "`<source> -> <target>: <guidance> <pitfalls>`", outgoing hops only |
| `spec§4.3` | `executor/_decide.py` template IDs | `guidance_v1`, `controller_v1` |
| `spec§4.3` | `executor/_decide.py` `ASSERTION_PHRASES` | draft assertion-phrase list for the advice post-check |

**Tests.** `tests/unit/executor/` (fakes in `tests/fakes/`), on the 0009 backbone fixture:
START→END path against the graph's edges; DECIDE with one and with several admissible
actions; invalid choice; guidance failure; discarded advice; reserve values per node;
options and triggers refused at the reserve; forced template; revisit cap; every §5.2 row
by a scripted fault (integrity); `ConditionError`; one rerun then `system_fail`; timeout;
placeholder refusal; regions initialised before the first condition; graph and vocabulary
not mutated; every true trigger fires, conditions are read once, a later trip refused at
the reserve is logged. Sixteen deliberately broken versions of the loop each fail at
least one test.

## Alternatives considered
- **Copying the 0009 cost table into the executor** — two tables could drift; B5 and the
  reserve must agree.
- **Static reserve from the graph field** — it cannot follow the path actually taken; the
  spec writes it as computed.
- **First true trigger only** (the first draft of this record) — departs from §4.3; a
  second needed check (e.g. pneumothorax after effusion on one pleura read) would be
  dropped silently, and edge order would be a hidden priority that evolution could change
  without the edit grammar or the validator knowing.
- **First-only plus at most one TRIGGERS edge per ASSESS_REGION node** — makes order
  irrelevant but forbids the graphs that edit E3 (advised → triggered) produces.
- **Re-reading trigger conditions after each side trip** — makes one check's result decide
  whether another fires, i.e. an order dependence the graph does not show.
- **Configurable fakes in `src/backends/stubs.py`** — puts test behaviour in the package.
- **Failure codes in `PathStep.action` or a tracer extension** — overloads a field, or
  changes the tracing module's protocol; an additive state field reaches the per-study
  log unchanged.
- **Thread-based timeout now** — no real model calls to interrupt; adds concurrency to a
  deterministic loop.

## Consequences
- **7b (node runners):** implement runners for every non-executor node type against
  `NodeContext`:
  - **ASSESS_REGION:** request with the region question sets and
    `region_output_schema(covers, crop_side=...)` (input → crop side per 0009 Q3); one
    stricter retry; item-by-item parsing with synonym lookup → OTHER → drop (decision 0004
    amendment); `record_region_answer(..., vocab=, crop_side=)`; `concept_unmapped` via
    `report_failure`; the empty-reply rule (Q3).
  - **RECORD:** `merge_bilateral`.
  - **Writer:** the negative rule (Q7) and the forced-template writer (`ForcedTemplate`).
  - Copy the graph input (e.g. `crop:left`) into `EvidenceEntry.input`; with 0009 Q3 that
    lets a later decision merge pleural-side crop entries (open question in 0005).
- **Phase 2:** JSONL tracer; hard timeout around backend calls.
- **Arm B (M4):** guidance from tool descriptions instead of the subgraph is not wired up;
  it is tracked as its own issue and is required for M4.
- **Pre-registration:** freeze the assertion-phrase list and template IDs; drop the markers
  and set this record to final.
- **P0:** integer call cap and `reserved_for_guaranteed` in every graph.
- **The reserve may starve optional checks.** It is a worst-case bound: every remaining
  ASSESS_REGION is costed at its `max_calls` (incl. the retry) and F1 at 3. With 7 regions
  that is 7 × 2 + 1 + 1 + 3 = 19 calls held back at START. Under a tight cap, optional
  checks would almost never be admissible, arm D would in effect run with no optional
  checks, and RQ2 would test less than it claims. Therefore:
  - **P0 must report the `budget_floor` rate** (per arm, per decision node and trigger);
  - **the call cap is chosen with this reserve in mind**, so the non-reserved budget
    leaves room for optional checks.

## Amendments

### 2026-10-20 — Scripted backends move into the package
**Why the earlier rejection is revisited.** This record kept the fakes in `tests/fakes/`
and rejected "configurable fakes in `src/backends/stubs.py`" because they were test
doubles: test behaviour does not belong in the package. The scripted VLM, text LLM,
classifier, guidance LLM and controller are now also used outside the tests, by the seed
demo run and by later dry runs (§12.3, §14 M3). A script in `scripts/` cannot import from
`tests/`. So they are now scripted **backends**: implementations of the `backends`
protocols that return scripted outputs instead of calling a model. They live in clearly
named modules of their own, not in `stubs.py`, so a scripted run is never mistaken for a
model run by its imports.

**Decision.**
- `chestxpg.backends.scripted`: `ScriptedVLM`, `ScriptedTextLLM`, `ScriptedClassifier`,
  `ScriptedGuidance`, `ScriptedController`, the call-metadata helper `meta`, the
  `UNPARSABLE` / `EMPTY` script markers, `sentences_reply` and `perfect_writer`. It
  imports nothing above `backends` (decision 0002 order; tested).
- `chestxpg.executor.scripted`: `make_backends` (a `Backends` bundle with scripted or stub
  defaults) and `plan_writer` (a report writer that answers with the code plan). They
  build executor types (`Backends`, `plan_report`), so they cannot live in `backends`.
- Behaviour is unchanged; the code moved as it was. The `Stub*` classes and the protocols
  are unchanged.
- Test doubles stay in `tests/fakes/`: `ScriptedRunners` (scripted node runners) and
  `InMemoryTracer`.

**Consequences.** Tests import the scripted backends from the package. A run on scripted
backends must say so in its logs; the demo-run task records this in the run manifest and
the summary.

### 2026-10-28 — Calls a runner made before raising are traced and counted
**Problem.** §4.2 (spec v0.7, B2.4): "Calls a runner made before raising an exception must
also be logged and counted." The calls a runner reports through `NodeContext.log_call` were
traced and counted only when the step was committed, after `runner.run` returned. A runner
that raised (e.g. an ASSESS_REGION read whose stricter retry hit a backend error) lost the
calls it had already reported: they were in no call record, no budget and no study total.

**Decision** (`executor/_attempt.py::Attempt._run_node`):
- If `runner.run` raises, the calls already reported on the node's context are traced
  (node ID, the step the node would have taken, the attempt) and added to the attempt's
  budget (`calls_used`, tokens), then the exception propagates to the §5.2 rerun handling
  unchanged.
- **No path step is added.** The node did not complete its step (decision 0013). When the
  final attempt is the failing one, the budget change reaches the `study_end` step record;
  the calls of a failed earlier attempt are in the call log and the study totals.
- The study totals (§9.3 realised calls) therefore count every reported call of every
  attempt. A recovered study's final budget still counts only the rerun (fresh budget,
  V7-10).
- In the reviewer API, such calls have no node step to join, so they are listed with the
  study's unjoined calls.
- **A backend call that raises** returns no response, so the runner cannot report it. It is
  logged at the runners' backend boundary instead (`runners/_backends.py`): every standard
  runner calls the VLM, text LLM and classifier through wrappers that, when the backend
  raises, report the call with status `error`, no output and zero tokens and latency
  (model `<unavailable>`, as for a failed guidance call), then re-raise. The handler above
  then traces and counts it with the runner's other calls. Guidance and controller calls
  are made by the executor and were already logged this way.

**Tests:** `tests/unit/executor/test_budget_failures.py` (calls of both failed attempts
traced and counted; the step the calls carry; no path step), the `raised_after_calls`
replay scenario in `tests/unit/executor/test_step_records.py`,
`tests/unit/executor/runners/test_backends.py` (a raising VLM, text LLM and classifier call
each logged with status `error`; a region read whose retry raises logs both calls), and the
seed study whose heart read raises on its retry, where every VLM request is now traced
(`tests/integration/test_seed_graph.py`). The scripted test runner gained
`Visit.calls_before_raise`.

### 2026-10-28 — The forced template at budget exhaustion is checked
**Decision** (spec v0.7.1 CC-1, B2.21; `executor/_attempt.py::Attempt._budget_exhausted`):
the `ForcedTemplate` protocol is unchanged, but the report it returns now carries its own
check results (`Report.final_check`). The standard forced template (`CheckedTemplateWriter`,
decision 0010 amendment of 2026-10-28) runs the code checks on its output as in F1. After
the `forced_template` record, the executor adds one `template_check_failed` record (same
step and node, no cause) naming every check whose result is `false`, and keeps the template
report. A forced template whose results are all `true` or not recorded adds nothing.

**Tests:** `tests/unit/executor/test_budget_failures.py` (a failing result is logged with
the failing check names; a passing one adds no record).

### 2026-10-28 — A `budget_floor` names its refused targets
**Problem.** A refused optional check was identified only in the free-text `detail`, so its
trigger edge could not be counted (B2.17: `budget_floor` per decision node and trigger).

**Decision** (`state/models.py::FailureRecord.targets`, `executor/_attempt.py`): every
`budget_floor` record lists the optional nodes it refused in `targets`. A refused trigger
logs one record at the triggering node naming its target. A DECIDE visit still logs **one**
record however many options were refused (§5.2 "one per DECIDE visit"), naming all of
them, so records per decision node stay refused visits. `detail` is unchanged. `targets` is
empty for every other failure and in logs written before the field.

**Tests:** `tests/unit/executor/test_budget_failures.py` (a refused option and a refused
trigger name their targets), `tests/unit/executor/test_loop.py` (only the later, refused
trigger is named), `tests/unit/state/test_models.py`.

### 2026-10-29 — The reserve at START is written into the graph and checked
**Problem** (Spec v0.7 §3.1, §4.3; V7-13). Q1 and conflict **e** left
`budget.reserved_for_guaranteed` as an integer that had to be present but was never used:
the executor computes the reserve itself, so the recorded number could be anything.

**Decision:**
- **The graph builder writes the executor's reserve at START** into
  `reserved_for_guaranteed` (19 for the seed), and **B5 checks it** against the computed
  value (decision 0009 amendment 2026-10-29). The executor still reads its own per-node
  table at every step; the recorded number is a reviewable copy of that table's START
  entry, not an input to admissibility.
- **One computation:** the per-node reserve (`guaranteed_reserves`) and
  `GUARANTEED_TYPES` (with its `DRAFT(spec§3.1)` marker) move from `executor/_graph.py` to
  `validation/_budget.py` and `validation/_rules.py`, because the validator cannot import the
  executor. `GraphView.reserve` is built from it; `reserve_at_start(graph, vocabulary)`
  keeps its signature and is what the builders call.
- The executor still refuses a placeholder reserve before any call (unchanged).

**Tests:** `tests/unit/validation/test_validator.py` (the recorded reserve equals
`reserve_at_start` for every valid fixture; a differing or placeholder reserve fails B5),
`tests/integration/test_seed_graph.py` (the seed records 19).

### 2026-10-29 — Advice length cap
**Problem** (Spec v0.7 §4.3 "Advice length cap: 120 tokens", §20 #26). The guidance call
decoded with `DecodingParams(temperature=0)` and no length limit, although the spec caps
the advice. The cap is a recommendation, not a final decision (§20 #26 is open until M3).

**Decision** (`executor/interface.py`, `executor/_attempt.py`):
- **`ExecutorConfig.advice_max_new_tokens`**, default `ADVICE_MAX_NEW_TOKENS = 120`, marked
  `DRAFT(spec§20#26): advice cap 120 tokens`. The guidance call's decoding is temperature 0
  with `max_new_tokens` set from it. The guidance call is made by the executor's DECIDE
  step, not by a node runner, so the setting is on `ExecutorConfig`, not `RunnerConfig`
  (decided 2026-10-29).
- The controller's decoding is unchanged (no cap). A failed guidance call is logged with
  the capped decoding.
- The guidance context (with its decoding) is hashed into `guidance_input_hash`, so that
  hash changes for every decision with a guidance call.

**DRAFT marker added:** `spec§20#26` at `executor/interface.py` `ADVICE_MAX_NEW_TOKENS`.

**Tests:** `tests/unit/executor/test_decide.py` (the guidance decoding carries the cap and
the controller's does not; the cap is read from `ExecutorConfig`; a failed call's record).

### 2026-10-29 — The controller's budget is after the DECIDE node's own calls
**Problem** (Spec v0.7.1 CC-6, §3.3). `ControllerContext.calls_remaining` was computed
before this DECIDE node's guidance and controller calls were committed, so it included
those 2 calls. Admission was already correct: it adds the same 2 calls as overhead.

**Decision** (`executor/_attempt.py::_controller_budget`): the controller receives
**calls remaining − reserve of the continuation − the DECIDE node's own calls** (its
worst-case cost from the 0009 table, 2 when it has an `OPTION` edge, which every
two-step DECIDE has). The value is the same whether the guidance call succeeds or fails
(a failed call still counts, amendment 2026-10-28). Admission is unchanged. The
controller's input hash changes with the value.

**Tests:** `tests/unit/executor/test_budget_failures.py` (`(40 − 4) − 7 − 2`, with and
without a failed guidance call; replaces
`test_controller_sees_only_the_non_reserved_budget`).

### 2026-11-08 — The controller's raw reply and the template hash are logged
**Problem.** The controller's call record logged the chosen action as its raw output, so a real
model's reply (its JSON with the reason) was lost; §12.3 asks for the raw output untruncated.
The template hash was always None.

**Change** (decision 0016). `ControllerResponse` has an optional `raw_output`: when a backend
gives it, the call record's raw output is that reply; otherwise the action, as before (the
scripted controller). `CallMeta` has an optional `template_hash`, which the call record now
takes from the backend; None for backends that render no template. Admission, the chosen
action and the decision record are unchanged.

**Tests:** `tests/unit/executor/test_call_log_fields.py`.

### 2026-11-10 — The guidance call names its DECIDE node (decision 0017)
`GuidanceContext` gains `current_node`, the DECIDE node being advised. The path holds that
node only after it decides, so the context could not name it before. The executor sets it;
the guidance template shows it. `PROCEED` is exported for the controller's template, which
gives proceed one fixed description.

**Tests:** `tests/unit/executor/test_decide.py`.

### 2026-11-13 — GENERATE_REPORT makes no call (spec v0.7.3 W-1)
- **Costs:** GENERATE_REPORT 0 and FINAL_CHECK 1 (decision 0009 amendment 2026-11-13). The
  reserve ahead of every node before the report falls by 3.
- **Budget exhaustion before the report:** GENERATE_REPORT costs nothing, so the budget can
  run out before the report only at an earlier node (a region read or the verifier). The
  forced template is unchanged: the same rendering as GENERATE_REPORT.
- **Renamed:** a failing check of the forced template is logged `final_check_failed`, which
  replaces `template_check_failed`. `FailureRecord` reads `template_check_failed` as
  `final_check_failed`, so older logs still load.
- **`ForcedTemplateCause`:** only `budget`, zero by construction on a valid graph.
- **No report at FINAL_CHECK:** the runner raises, which the executor logs as `system_fail`
  (decision 0010 amendment 2026-11-13).
- **Text-LLM roles:** the verifier's and the final check's reviews only.

**Tests:** `tests/unit/executor/test_budget_failures.py`, `test_loop.py`, `test_contract.py`.

### Amendment 2026-11-25: arm B's guidance (Q6 d)

Arm B passes generic tool descriptions instead of the subgraph through its own context type
(`AgentGuidanceContext`, decision 0021); its tool descriptions are a fragment of its template
set. `suggested_action`, `asserts_finding` and `finding_terms` are exported by
`chestxpg.executor` so arm B applies arm D's advice rules.
