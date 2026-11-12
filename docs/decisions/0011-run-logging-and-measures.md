# 0011 — Run logging and process measures

- **Date:** 2026-10-20
- **Status:** draft
- **Spec:** §4.1, §5.2, §5.5, §7.2, §10.2, §12.3, §12.4, §13 item 4; decisions 0002, 0005, 0007, 0010

## Context
§12.3 lists the fields of the per-call, per-study and per-decision logs; §12.4 asks for
pinned, reproducible runs; §10.2 lists the process measures. The executor (decisions 0007,
0010) already builds every record and calls a `Tracer`, but the Phase 0 tracer was a stub.
The spec fixes neither the file layout, nor how a crash mid-write is handled, nor the
denominator of any rate. Some measures need facts the logs did not carry distinctly: why a
forced template was used, and which conflicts are only advisory.

## Decision
**Layout: one run directory per run, one file per record type.**

| File | Contents |
|---|---|
| `manifest.json` | the run manifest, canonical JSON (decision 0008's encoding) |
| `calls.jsonl` | one `CallRecord` per line |
| `decisions.jsonl` | one `DecisionRecord` per line |
| `studies.jsonl` | one `StudyRecord` per line |
| `summary.json`, `summary.md` | written by `summarize` |

- One file per type because volumes differ (calls far outnumber studies) and most
  measures read only the study file. Every line still carries `record_type` and
  `log_schema`, so a line is self-describing.
- **Lines:** JSON with sorted keys, compact separators, UTF-8, LF; each line is flushed as
  soon as it is written and `close()` syncs to disk.
- **Run directories never go into the repository,** demo runs included, so the rule is
  uniform. They hold dataset-derived text (§13 item 4: raw model output and report text).
  `runs/` is in `.gitignore`.

**Record models** (`tracing/records.py`; additive fields with defaults, so the executor's
existing constructor calls are unchanged):
- `record_type` (`"call"`, `"decision"`, `"study"`), `log_schema` (1) and `logged_at`,
  stamped by the tracer from its clock.
- **`RunManifest`:** `run_id`, `arm`, `split`, `graph_id`, `graph_sha256`,
  `vocabulary_sha256`, `node_types` (node ID → type, for per-node measures), `config`,
  `code_version` (passed in by the caller: **the tracer never runs git**), `started_at`,
  `ended_at`, `log_schema`. Built with `RunManifest.for_run(...)`, which computes the hashes.
- The `"<unhashed>"` marker for a vocabulary built without file bytes moved from the
  executor into `tracing.records`; the executor imports it.

**Writing** (`tracing/writers.py`). The `Tracer` protocol is unchanged.
- `JsonlWriter(path)`: `write` appends one line and flushes; `close` syncs; writing after
  close raises `TracingError("writer_closed")`.
- `JsonlTracer(out_dir, *, manifest=None, clock=None)`:
  - refuses a non-empty `out_dir` (`run_dir_not_empty`), creates it, and writes the
    manifest with `started_at`;
  - `close()` adds `ended_at`; it is idempotent and the tracer is a context manager;
  - **clock:** any callable returning an ISO 8601 string; the default is UTC with
    milliseconds. Tests inject a counter, and two runs then give byte-identical files;
  - **without a manifest** (the Phase 0 call `JsonlTracer(out_dir)`), one is derived from
    the first call or study record, with no config, code version or node types. A run that
    logs nothing (or only decisions) then has no manifest.
- **Hashed study IDs (§4.1):** the tracer rejects any `study_hash` that is not a SHA-256
  hex digest (`study_id_not_hashed`). The models stay permissive, so in-memory tests keep
  readable IDs. There is no hashing helper: hashing, and any salt, happens at data loading
  (M0).

**Reading** (`tracing/reader.py`): `load_run(run_dir) -> RunLog(manifest, calls,
decisions, studies, problems)`. Each line is validated against the model of its file. A
last line without its newline (a crash mid-write) is skipped and listed in `problems`.
Anything else is a `RunLogError` with `code`, `file` and `line`: `manifest_missing`,
`manifest_invalid`, `line_invalid` (bad JSON, wrong record type for the file, invalid
fields), `schema_unsupported`.

**Raw model output** is stored in full, never truncated (§12.3; needed to audit parse
failures). A size cut-off can be added if P0 shows it is needed.

**Summary** (`tracing/measures.py`): `summarize(run_dir, *, vocabulary=None) ->
MeasureSummary`, also written as `summary.json` and `summary.md`. Studies are grouped by
(`run_id`, `arm`, `graph_id`) from their records; calls join a group by the same three
fields, decisions by run and study hash. Every rate keeps its numerator and denominator.

| Measure | Definition (numerator / denominator) |
|---|---|
| Region coverage | (study, region) pairs `assessed` or `not_assessed` / all (study, region) pairs in the final state |
| `not_assessed` rate, per region | studies with the region `not_assessed` / studies that have the region |
| Limitation-sentence rate | `not_assessed` (study, region) pairs with their limitation sentence / `not_assessed` pairs; also limitation sentences per study |
| Traceability, structural | final-report sentences citing entries (limitation sentences: a region) / all final-report sentences |
| Traceability, verified | sentences whose cited entries all exist in the evidence (limitation sentences: the region is `not_assessed`) / all final-report sentences |
| OTHER rate | OTHER entries / all entries, merged entries (`derived_from`) excluded; also studies with ≥ 1 |
| Unanswered pertinent negatives (0005) | unanswered yes/no questions / yes/no questions of assessed regions; also studies with ≥ 1. Needs `vocabulary=`, hash-checked against the manifest (`vocabulary_mismatch`); otherwise "not computed" |
| Failures, by `FailureCode` | every code, zeros included: total, mean per study, studies with ≥ 1 / studies. Covers the unmapped-concept rate (`concept_unmapped`) and unsupported-negative removals (`unsupported_negative`), plus `parse_fail`, `refused`, `budget_floor`, `system_fail`, `contradiction_unresolved`, … |
| `forced_template` by cause (0010) | per cause `final_check`, `writer`, `budget`, `unknown`: total, studies with ≥ 1 / studies |
| `certainty_mismatch` (0010) | conflicts of that type: total, studies with ≥ 1 / studies |
| Conflicts | per type and status, in two groups: **advisory** (`ADVISORY_CONFLICT_TYPES`: `llm_flag`, `unsided_written_separately`) and **handled by the verifier** (every other type). Only the second group may feed the §7.2 conflict statistics |
| Advice adherence (0007) | decisions that followed the suggested action / decisions with a suggested action |
| Discarded advice (0007) | decisions with discarded advice / decisions where advice was generated (more than `proceed` admissible) |
| Calls, tokens, latency, GPU-s per study | n, total, mean, median, max over studies (`StudyTotals`); GPU-s over studies that logged it |
| Calls, tokens, latency per node | per `node_id`: totals and calls per study, from the call log |
| Report length | final report words and sentences per study (studies with a report) |
| `study_normal` distribution | counts of `true`, `false`, `undetermined`, `missing` (descriptive) |

Out of scope: measures that need reference text (errors by category, check help/harm,
advice help/harm) and §10.2's internal contradiction rate, which needs the outcome detector
that must differ from the in-pipeline one (§5.5). `contradiction_unresolved` is reported only
as an in-pipeline failure count.

**CLI:** `python -m chestxpg.tracing summarize <run_dir> [--vocab PATH]` writes the summary
files and prints the Markdown; exit status 2 for an unreadable run, a vocabulary that is
not the run's, or an unreadable vocabulary file.

**Changes outside tracing** (each its own commit; **flag for Ali in the PR**):
- **`refactor(state)`:** `LLM_FLAG`, `UNSIDED_WRITTEN_SEPARATELY` and
  `ADVISORY_CONFLICT_TYPES` are defined once, next to `Conflict` in `state/models.py`; the
  verifier and the writer use them, and tracing imports them (tracing may import state,
  decision 0002). `CERTAINTY_MISMATCH` was added the same way in the summary commit, for
  the certainty-mismatch measure.
- **`feat(executor)`:** `FailureRecord.cause: str | None = None`, set by every
  `forced_template` site with a `ForcedTemplateCause` value (`final_check`, `writer`,
  `budget`), and `NodeContext.report_failure(..., cause=)`.
- **`fix(executor)`:** study records log every report version (`state.report_versions`),
  plus the final report when a path set it without recording a version (the empty report
  after `system_fail`). Before, only the final report was logged.

**Forced-template cause for older logs.** The summary reads `cause`. For logs written before
the field existed, it falls back to the failing node's type from the manifest's
`node_types`: FINAL_CHECK → `final_check`, GENERATE_REPORT → `writer`, anything else →
`unknown`.
- **Limitation found while implementing:** the budget case is logged at the last node on the
  path, not with `node_id = None` as the plan assumed. Usually that is GENERATE_REPORT, so a
  legacy budget record is misread as `writer`. This is why the explicit field was needed;
  the fallback is only for logs written before it.

**DRAFT markers introduced:**
- `# DRAFT(spec§5.5)` on `ForcedTemplateCause` (`state/models.py`): the cause values
  `final_check`, `writer`, `budget`.

## Alternatives considered
- **A single log file with a type field** — one global order, but every reader filters the
  large call stream to get at the study records.
- **Inferring the forced-template cause from `node_id`** — no executor change, but
  misattributes the budget case (above) and depends on node types.
- **Truncating raw output** — smaller logs, but loses what parse-failure audits need.
- **Documenting hashed study IDs only** — an unhashed ID would reach the logs unnoticed.
- **Copying the advisory type strings into tracing** — two definitions that could drift.
- **Computing unanswered pertinent negatives in the executor and logging them** — another
  executor change; the summary can compute them from the state given the vocabulary.

## Consequences
- **Executor callers (P0 and later):** build `RunManifest.for_run(...)` with the frozen
  graph and vocabulary, pass `code_version` (e.g. the commit ID), use a fresh run directory
  under `runs/` (or outside the repo), and close the tracer.
- **Data loading (M0):** produce the hashed study IDs the tracer requires.
- **P0:** report the `budget_floor` rate (decision 0007) and check log size with raw output
  kept in full.
- **Evolution (§7.2):** take conflict statistics from the handled group only.
- **Pre-registration:** freeze the cause values and the measure definitions; drop the
  `spec§5.5` marker and set this record to final.
- **Schema changes:** a new required field or changed meaning raises `log_schema`; the
  reader rejects schemas it does not know.
- **Ali (executor and state owner):** review `FailureRecord.cause`, the report-versions fix,
  and the conflict-type constants.

## Amendments

### 2026-10-20 — Scripted runs are marked SIMULATED
**Problem.** Scripted backends (decision 0007 amendment) now drive the seed demo run and
later dry runs. Their logs have the same format as real runs, so a scripted run could be
read as real results.

**Decision** (`tracing/records.py`, `tracing/measures.py`):
- **Manifest:** the run's `config` records `backend_kind` (`tracing.BACKEND_KIND`):
  `"scripted"` for scripted backends, `"model"` for real models (`tracing.BackendKind`).
  The caller sets it, like `code_version`; every run on scripted backends must set it.
- **Summary:** `MeasureSummary.backend_kind` carries the value (None when not recorded).
  `summary.md` always states `Backends: scripted | model | not recorded` in its header,
  and for `scripted` adds the line **SIMULATED (scripted backends)** directly under the
  title. The CLI prints `summary.md`, so the line is visible there too.
- An unknown value is a log problem in the summary, never a guess.

**Demo run** (`scripts/demo_run.py`): records `backend_kind: scripted`, the demo-only cap
(`demo_max_calls` 33, `demo_reserved_for_guaranteed` 19) and the registered graph's hash in
the manifest config, and writes a README stating that the run is SIMULATED. Run
directories stay under `runs/`, never committed.

**Tests:** scripted, model, unrecorded and unknown values in the summary
(`test_measures.py`); the demo run's manifest and summary carry the flag
(`test_demo_run.py`).

### 2026-10-20 — Log schema 2: step records and call attempts
**Problem.** Study playback in the reviewer app needs the state as it changed at each step;
the study record has only the final state. Step records are specified in decision 0013.

**Decision** (`tracing/records.py`, `tracing/deltas.py`, `tracing/replay.py`,
`tracing/writers.py`, `tracing/reader.py`):
- `LOG_SCHEMA` is 2. New runs write schema 2 lines and manifests; `load_run` reads schema 1
  and 2 runs (`SUPPORTED_LOG_SCHEMAS`). Step lines must be schema 2.
- **`steps.jsonl`** holds `StepRecord`s (`record_type: "step"`): `study_start` per attempt
  with the initial state, `node` per executed step, `study_end` per study, each with a
  state delta (decision 0013). `JsonlTracer` writes them through `log_step`, the method of
  the new `StepTracer` protocol; the `Tracer` protocol is unchanged.
- **`RunLog.steps`** is the list of step records, or None when the run has no
  `steps.jsonl` (schema 1 runs). Its absence is not a problem or an error.
- **`CallRecord.attempt`** (default None, the value in schema 1 logs): the §5.2 attempt
  the call belongs to, so calls join steps by study, attempt and step without parsing
  `call_id`.
- **`DecisionRecord.attempt`** (added 2026-10-20 with the reviewer API; default None in
  schema 1 logs and in schema 2 logs written before it): set by the executor like
  `CallRecord.attempt`, so a decision joins its step by study, attempt, step and DECIDE
  node even when a rerun repeats the step. Additive, so the log schema stays 2.
- **Replay:** `replay_study(steps, study_hash)` rebuilds a study's final state from its
  final attempt; `diff_states` and `apply_delta` are the delta primitives.
- Tracing errors abort the run; they are never recorded as study failures. The executor
  re-raises a `TracingError` instead of rerunning the study or logging `system_fail`.
- `MeasureSummary.log_schema` is the version of the summary format (`SUMMARY_SCHEMA`, 1),
  not of the logs it reads; the summary does not use step records.

**Tests:** delta round trips and errors (`test_deltas.py`); records, `steps.jsonl`, schema 1
runs and replay (`test_step_records.py`); executor emission and exact replay
(`tests/unit/executor/test_step_records.py`, the end-to-end, seed and demo tests).

### 2026-10-28 — Per-study wall-clock time
**Problem.** §6 step 7 (spec v0.7, B2.15) asks for wall-clock time per study, recorded
separately from `latency_s`, which is the sum of call latencies.

**Decision** (`tracing/records.py`, `executor/executor.py`, `executor/_trace.py`,
`tracing/measures.py`):
- **`StudyTotals.wall_clock_s`** (seconds, default None): elapsed time from the start of the
  study's first attempt to its end, every attempt included, measured with
  `ExecutorConfig.clock` (monotonic by default; the clock the timeout already uses, so
  tests inject it). Additive with a default, so the log schema stays 2; records written
  before it read as None.
- **Summary:** `wall_clock_s_per_study` (n, total, mean, median, max over the studies that
  logged it), next to latency and GPU time; `summary.md` row "wall-clock (s) per study".
  The reviewer app shows it in the cost group, and labels latency as the sum of call
  latencies.
- **Determinism:** a wall-clock value differs between runs unless the executor clock is
  fixed. `scripts/demo_run.py::run_demo` takes `timer` (the executor clock; default
  `time.monotonic`) next to `clock` (the log stamps); the demo-run test and the web app
  fixture export pass a counting timer, so their runs stay byte-identical.

**Tests:** `tests/unit/executor/test_loop.py` (wall-clock over both attempts of a rerun),
`tests/unit/tracing/test_measures.py` (the statistic over studies that logged it, and its
summary row), `tests/integration/test_demo_run.py` (every demo study logs it).

### 2026-10-28 — Guidance calls, failures per node, side inconsistency, template checks
**Problem.** §10.2, §9.3 and §14 M2 (spec v0.7, B2.17) ask for a guidance-call rate, a
separate guidance-call count, and `budget_floor` and failures per node, decision node and
trigger. v0.7.1 §10.2 (B2.25) adds the cross-region side-inconsistency measure (CC-3) and
the `template_check_failed` rate by check (CC-1).

**Decision** (`tracing/measures.py`; new `GroupMeasures` fields, summary format unchanged
otherwise):

| Measure | Definition (numerator / denominator) |
|---|---|
| `guidance_call_rate` | decision records with a guidance call (`guidance_input_hash` set: more than `proceed` admissible) / decision records (DECIDE visits, every attempt) |
| `guidance_calls_per_study` | per study, its guidance calls (from the decision log, every attempt, so failed attempts count, §9.3); n, total, mean, median, max over the group's studies |
| `failures_by_node` | per node and failure code, for codes that occur at the node: total, mean per study, studies with ≥ 1 / studies (as `failures_by_code`). Failures with no node (`system_fail` after a rerun) are keyed `(study level)` |
| `budget_floor_by_decision_node` | per DECIDE node with a decision record in the group, zeros included: its `budget_floor` records, counted as above. One per refused DECIDE visit (§5.2), so total / `decide_visits` is the per-visit rate |
| `decide_visits` | per DECIDE node with a decision record in the group: its visits in the final states' paths (the attempts whose failures the states hold) |
| `budget_floor_by_trigger` | per TRIGGERS edge, keyed `<triggering node> -> <refused target>`: `budget_floor` records at nodes that are not DECIDE nodes, one per name in `FailureRecord.targets` (decision 0007 amendment of 2026-10-28), counted as above; edges refused at least once only |
| `template_check_failed` | studies with ≥ 1 `template_check_failed` / studies with ≥ 1 `forced_template` |
| `template_check_failed_by_check` | per `FinalCheckResult` check, zeros included: `template_check_failed` records naming it (their `detail` lists the failing checks, comma-separated) |
| `side_inconsistency` | studies with ≥ 1 (concept, OTHER text) whose findings include `bilateral` from one region and right or left from another region / studies |
| `side_inconsistency_by_concept` | the same, per concept (OTHER texts together under `OTHER`); concepts that occur only |

- **Findings for the side measure** are the `present_*` and `indeterminate` entries the
  writer writes: entries that are the source of a bilateral merge are left out (the merged
  entry stands for them), and `absent` entries never count. A merge of the two lungs is
  therefore not an inconsistency; a merged bilateral entry plus a one-sided entry from
  another region is. One region recording both sides is not cross-region.
- Failures come from the final state, so a recovered study counts its final attempt's
  failures (as `failures_by_code`); guidance calls come from the decision log of every
  attempt.
- `summary.md` gains one row per new value; the reviewer app shows them in its failures,
  conflicts and guidance groups (decision 0013 amendment of 2026-10-28).

- **`budget_floor` per trigger** reads the refused target from `FailureRecord.targets`.
  Records without it (logs written before the field) still count in `failures_by_node`,
  per triggering node, but not per edge.

**Tests:** `tests/unit/tracing/test_measures.py` (each new measure on hand-built logs,
including two refused triggers of one node, a DECIDE visit refusing two options and a
revisited DECIDE node; the Markdown rows).

### 2026-10-29 — OTHER entries whose text names an active concept
**Problem** (Spec v0.7 §10.2 "OTHER naming an active concept", §4.5; V7-9). An active
concept named in a region that does not ask it becomes OTHER with that text ("There is
consolidation."). The aggregator cannot attribute it, but evaluators read it, so its rate
is reported separately. The spec gives no definition or denominators; the ones below were
decided on 2026-10-29.

**Decision** (`tracing/measures.py`). An OTHER entry "names an active concept" when its
text contains an active concept's display name or synonym as a whole word or phrase, in
any case. Merged entries are excluded (OTHER is never merged). Needs the vocabulary:

| Field | Definition |
|---|---|
| `other_naming_active` | such entries / OTHER entries; `None` without a vocabulary |
| `studies_with_other_naming_active` | studies with ≥ 1 / studies; `None` without a vocabulary |
| `other_naming_active_by_region` | per vocabulary region (zeros included): `CodeCount` of such entries recorded by that region; empty without a vocabulary |

Markdown rows: "OTHER naming an active concept", "studies with OTHER naming an active
concept", "OTHER naming an active concept: <region>". The reviewer app shows them in the
"OTHER and unmapped concepts" block.

**Tests:** `tests/unit/tracing/test_measures.py` (display name and synonym matches, the
per-region counts, no vocabulary, the Markdown rows); `webapp/src/run/measures.test.ts`.

### 2026-11-04 — Hashed study IDs at data loading
"Hashing, and any salt, happens at data loading (M0)" is now done by `data/hashing.py`
(decision 0014): HMAC-SHA256 of the study ID's UTF-8 bytes with a secret key, as 64 lowercase hex
digits. The tracer's check is unchanged: it accepts that form and hashes nothing, so it cannot tell
a keyed hash from a plain SHA-256 digest. The demo run and the tests use the fixed test key of
decision 0014.

### 2026-11-07 — Report export from run logs (B2.16)
`chestxpg.evaluation.exports` (decision 0015) reads a run directory with `load_run` and writes
each study's final report text, keyed by study hash, to a report file labelled machine-generated
(spec v0.7 §13 item 1). It is run by `scripts/export_reports.py`. The header names the run ID,
arm, split, graph, vocabulary hash and code version; `simulated` follows the manifest's
`backend_kind`. The logs and their schema are unchanged: the export only reads them. It refuses
a log with problems, a repeated study or a study without a final report.

### 2026-11-08 — Template hashes from the backends; arm A's logs
`CallRecord.template_hash` now holds the hash the backend reports in `CallMeta.template_hash`
(the rendered template's SHA-256; decision 0016), and stays None for backends that render no
template. The record schema is unchanged.

Arm A has no graph, vocabulary or evidence state, so its runs are not written by `JsonlTracer`.
`chestxpg.arms` writes them with their own minimal records in `arm_manifest.json`,
`arm_calls.jsonl` and `arm_studies.jsonl` (decision 0016). `load_run`, the measures and the
reviewer app read graph runs only. A smoke-test run of the seed graph is an ordinary graph run
whose manifest `config` carries `smoke_test: true` and the template set's status.

### 2026-11-10 — SMOKE runs are measured only on request
`Split.SMOKE` labels smoke tests of the real models. A run manifest uses it if and only if its
config holds `smoke_test: true` (decision 0016 amendment). The measures refuse a SMOKE run with
`TracingError("smoke_run")` unless the caller passes `allow_smoke=True`; the command line takes
`--allow-smoke`. `MeasureSummary` gains `smoke_test` (false for every other run), and the
Markdown summary of a smoke run measured on request opens with a SMOKE TEST banner. Other runs'
measures are unchanged.

### 2026-11-13 — Measures after the writer model is removed (spec v0.7.3 W-1, §2.6)
B2.36:
- **`forced_template_by_cause`:** only `budget` and `unknown`. The writer's and the final
  check's causes are removed.
  - Older logs whose records carry those causes, or no cause, count as `unknown`.
  - The node-type inference for logs written before `cause` existed is dropped: it only ever
    gave the removed causes.
- **Renamed:** `template_check_failed` is now `final_check_failed`, with
  `final_check_failed_by_check` for the counts by check.
  - **The rate's denominator:** studies with a report, since every report is checked now
    (FINAL_CHECK, or the executor for the budget's forced template). It was studies with a
    forced template.
  - **The summary rows** are renamed to match.
- **Writer regenerations and the writer-reply parse rate:** §2.6 removes them. They were
  never separate measures here; the writer's calls are gone from the per-node costs and
  failures.
- **Kept:** `contradiction_unresolved`, `llm_flag` and `unsupported_negative`. The last is
  expected to be zero; Appendix C.6 statement 5 checks it on the integration corpus, the
  demo run's five seed scenarios.
- **The run manifest:** it records `report_region_order`, the report's fixed section order
  (§2.1). A manifest written before it reads back an empty list.

**Tests:** `tests/unit/tracing/test_measures.py`, `test_writer_reader.py`,
`tests/integration/test_tracing_e2e.py`, `test_code_report.py`.
