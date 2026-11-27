# 0002 — Module boundaries, dependency direction and mutability

- **Date:** 2026-10-19
- **Status:** draft
- **Spec:** §2, §3.1–3.2, §4.1–4.3, §5.1, §12.3

## Context
Phase 0 fixes the public interfaces of modules 2–9 before any behaviour exists. The project
rules forbid changing another module's public interface later without discussion, so
ownership and import direction need to be explicit now.

## Decision
**Addition to the planned package layout:** a top-level `src/chestxpg/enums.py` holds the
spec enums shared by several modules (decision 0001). Without it, `state`, `vocab`,
`backends` and `tracing` would import enums from each other.

**Ownership.**

| Module | Owns |
|---|---|
| `enums.py` | shared spec enums, incl. `Outcome` and `FailureCode` |
| `vocab` | `Vocabulary`, `Concept`, `QuestionSet`, `load_vocabulary` |
| `graph` | `Graph`, `Node` union and node classes, `Edge`, `Budget`, `CyclePolicy`, `Placeholder`, `load_graph`/`save_graph`, `GraphRegistry` |
| `state` | `State`, `EvidenceEntry` and the other §4.1 models, `OTHER_CONCEPT_ID` |
| `conditions` | `Condition`, `parse`, `evaluate` |
| `validation` | `CheckId`, `CheckFailure`, `ValidationResult`, `validate` |
| `backends` | protocols `VLM`, `GuidanceLLM`, `Controller`, `Classifier`, `TextLLM`; request/response types; `Stub*` classes |
| `tracing` | `CallRecord`, `StudyRecord`, `DecisionRecord`, `Tracer`, `JsonlWriter`, `JsonlTracer` |
| `executor` | `execute`, `NodeRunner`, `StudyInput`, `Backends`; re-exports `Outcome`, `FailureCode` |
| `viz` | `render` |

`Outcome` and `FailureCode` are defined in `enums.py` rather than `executor` because
`state.PathStep` and the tracing records use them; `executor` re-exports both.

**Dependency direction** (an arrow means "imports"; no cycles):

```
enums ← state ← backends ← tracing ← executor
enums ← vocab ← conditions (also ← state, graph: `evaluate` takes the graph Budget)
graph ← validation (also ← vocab)
graph ← viz
executor ← graph, vocab, state, backends, tracing
```

`graph` imports nothing else from the package; `vocab` and `state` import only `enums`.

**Backend boundary.** Backends receive template IDs and structured inputs only, never
prompt text. They return raw output, an optional parsed form and `CallMeta`; they never
decide the call outcome, retries or failure codes — the executor does (§5.2). What each
role may see follows §2/§5.1: the controller context has no graph field;
`TextLLMRequest` has no image field (I3 also at the backend boundary). The executor builds
the `StateSummary` passed to the guidance LLM and controller; `State` has no `summary()`
method.

**Mutability.**
- Graph models are frozen (a graph is an immutable registry artefact). `Graph.nodes` and
  `Graph.edges` are tuples; the remaining lists (`covers`, `coverage_list`) are still
  Python lists, immutable by convention.
- `EvidenceEntry` and `Support` are frozen. With `validate_assignment`, pydantic keeps an
  invalid value after a failed `mode="after"` model check, so a mutable entry could be left
  violating R2. A changed entry is a new entry made with **`EvidenceEntry.replace(**changes)`**,
  which rebuilds it through the constructor so every rule (R2, `other_text`, provenance) is
  checked again; a test checks that `replace()` enforces R2. `model_copy(update=...)` skips
  validation and must not be used to change entries.
- The other `State` models are mutable with `validate_assignment=True`. Their cross-field
  rules (`State`: `run` iff arm F; `ReportSentence`: `region` iff limitation) are
  `mode="before"` model validators, which run on assignment before the new value is stored,
  so a rejected assignment leaves the model unchanged (tested).
- Backend request/response types and log records are frozen.

## Alternatives considered
- Enums in `state/enums.py` — makes `vocab` and `tracing` depend on `state` for schema
  types that are not state.
- `Outcome` in `executor`, next to the node contract — `state` would import `executor`,
  which imports `state`.
- Mutable evidence entries with a field-level R2 validator — closes the assignment hole
  only for `assertion`, not for a later change of `concept`.

## Consequences
- Phase 1 module owners implement behind these signatures; any signature change needs a
  discussion and an update here.
- The verifier and RECORD (bilateral merge, R6) must create new entries, not edit old ones:
  `replace()` for a changed entry, a new entry with `derived_from` for a merge.

## Amendments

### 2026-10-19 — `state.rules` imports `vocab`
`state.rules` imports `vocab` (`QuestionSet`, `Vocabulary`) to apply question sets,
allowed sides and pertinent negatives (decision 0005). There is no cycle: `vocab` imports
only `enums`. The other `state` modules still import only `enums`:
`enums ← vocab ← state.rules`, `enums ← state.models`.

### 2026-11-04 — The `data` module
`src/chestxpg/data/` owns the M0 pipeline for MIMIC-CXR (decision 0014): `prepare`, the strata
source, the splits. It imports `enums` and `vocab`, and nothing imports it yet:
`enums ← vocab ← data`.

### 2026-11-07 — The `evaluation` module
`src/chestxpg/evaluation/` owns the evaluators (decision 0015): the `Evaluator` protocol, the
gate scoring and paired vectors, RadGraph F1, the GREEN parser, the CheXbert strata source,
checkpoint pins, the stub models, the model adapters and the report export from run logs. It
imports `vocab`, `data` (`Stratum`, `file_sha256`, the report files) and `tracing` (the run
logs), and nothing imports it yet: `vocab, data, tracing ← evaluation`. The modules of the
optional `evaluators` extra (PyTorch, transformers, GREEN's package) are imported only inside
its model adapters, never at package import.

`data` also owns the report-file format (`data/report_files.py`) and the reference export
(`data/references.py`), so that both exports and the scoring script share one format without
`data` importing `evaluation`.

### 2026-11-08 — The `models` and `arms` modules
`src/chestxpg/models/` owns the real model backends (decision 0016): configuration, template
sets, images and crops, the engine and the backends behind the `backends` protocols. It
imports `backends`, `executor` (`Backends`) and `tracing` (`BackendKind`):
`backends, executor, tracing ← models`. It never imports `evaluation`, and `evaluation` never
imports it, because the two run in separate environments (the `models` and `evaluators` extras
conflict). Their extras' packages are imported only inside the loaders.

`src/chestxpg/arms/` owns arm A's single pass and its graph-less records (decision 0016). It
imports `backends`, `enums` and `tracing` (`JsonlWriter`, `StudyTotals`). `evaluation`'s report
export imports it to read arm A's logs: `backends, tracing ← arms ← evaluation`.

`backends` gains the free-text request and response types and the `FreeTextVLM` protocol, all
additive; the `VLM` protocol is unchanged.

### 2026-11-17 — The `diagnostics` module (decision 0019)
`diagnostics` reads run logs and replays their replies through the runners' parsing. It imports
`executor` (`executor.runners`), `tracing`, `validation`, `vocab`, `state` and `enums`; nothing
imports it: `executor, tracing, validation, vocab ← diagnostics`. `models` now also imports
`executor.runners` (`ClassifierLabel`, to check the classifier table); it already imported
`executor`. `validation` exports `ASSESS_TEMPLATE_PREFIX` and `CROP_TEMPLATE_SUFFIX` (additive).

### 2026-11-28 — The `evolution` module (decision 0024)
`src/chestxpg/evolution/` owns operation sets and their applier, the never-editable guard, the
executable library, the aggregator and the refiner round. It imports `graph`, `validation`,
`vocab`, `state`, `tracing` (run logs, `measure_log`), `backends` (the `Refiner` protocol) and
`evaluation.labels` (the gate rule's and label evaluator's names, to read score rows); nothing
in `src` imports it, only scripts: `graph, validation, vocab, state, tracing, backends,
evaluation ← evolution`. `models` gains `models/refiner.py` (the `Refiner` protocol on an
engine), which imports neither `evolution` nor `evaluation`. `backends` gains
`RefinerRequest`, `RefinerResponse`, the `Refiner` protocol and `ScriptedRefiner` (additive).
`validation` exports `CROP_NAMES`, `PROBE_K`, `VARIANT_CODES` and `VERIFY_VARIANT` (additive).
