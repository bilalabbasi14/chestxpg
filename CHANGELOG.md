# Changelog

Milestone releases of the ChestXPG graph core. Versions are tagged on `main` after merge
(`v<version>`); the CI release job attaches the rendered graphs and graph files. Everything
is a draft until the vocabulary and the seed graph are frozen (spec §6 step 1, M2b).

## [0.3.0-reviewer-app-s1] — unreleased (tag `v0.3.0-reviewer-app-s1` after merge)

Stage 1 of the reviewer web app (decision 0013): read-only review of graphs and run logs in
a browser. Nothing in it runs models, edits graphs or writes logs.

### Added
- **Decision 0013**: the reviewer web app design (principles W1–W5, stages S1–S4, views,
  API, per-step trace records, data governance and hosting, build plan), with amendments for
  the backend API and production serving.
- **Per-step trace records** (log schema 2): `steps.jsonl` with `study_start` per attempt
  (the logged initial state), one `node` record per executed step and one `study_end` per
  study, each with a state delta; `tracing.replay` / `replay_study` rebuild the final state
  exactly (integrity-tested for every end-to-end, seed, executor and demo study).
  `CallRecord.attempt` and `DecisionRecord.attempt` join calls and decisions to steps.
- **Read-only backend API** `chestxpg.webapi` (FastAPI): `/api/v1` meta, graph registry,
  graph with validation per check (the seed's B5 marked `placeholder_cap`), worst-case calls
  and reserve, structured diff, runs with summary, studies, and step playback with joined
  calls and decisions and the replayed state. Path-safe IDs only, GET only; binds to
  127.0.0.1 with a hosting-rules warning otherwise; deterministic OpenAPI export.
- **Reviewer web app** in `webapp/` (React, TypeScript, Vite, React Flow): disclaimer on
  every page and non-dismissible SIMULATED / DRAFT badges; graph list and explorer with the
  validation panel; graph diff; run list; run page with the summary dashboard (every rate
  with numerator and denominator; advisory and resolved conflicts apart) and the study list;
  study playback (path on the graph, step slider, attempts, step panel with model calls,
  evidence diff, conflicts, failures and DECIDE choices, region strip) and the report view
  (sentence to evidence links, versions, final checks, removed sentences). The graph,
  diff and study pages load React Flow lazily.
- **Production serving**: `python -m chestxpg.webapi --serve-frontend webapp/dist` serves
  the built app and the API from one localhost server.
- **Tests**: Vitest unit and interaction tests (jsdom) on fixtures exported from the API
  (`scripts/export_webapp_fixtures.py`, drift-checked), and a Playwright end-to-end smoke
  test in Chromium over a SIMULATED demo run (`scripts/serve_e2e.py`).
- **CI**: frontend job (generated types, typecheck, lint, tests, build) and an end-to-end
  job (pre-installed Chromium if present, else Playwright's Chromium only; report kept on
  failure).
- Shared logic exposed for the API instead of copied: `viz.graph_diff`,
  `validation.worst_case_calls`, `executor.reserve_at_start`, `tracing.measure_run` /
  `measure_log`.

### Changed
- Tracing errors abort the run instead of being recorded as study failures.
- Dependencies: FastAPI 0.142.2 (Starlette 1.7.0 as a uv constraint), uvicorn; dev: httpx;
  frontend toolchain pinned exactly in `webapp/package-lock.json`, with jsdom 29.1.1,
  @testing-library/react 16.3.3 and @playwright/test 1.63.0 for tests.
- Package and web app version 0.3.0.

## [0.2.0-seed-draft] — unreleased (tag `v0.2.0-seed-draft` after merge)

### Added
- **Seed graph `seed-v0-draft`** (decision 0012), built by `scripts/build_seed_graph.py`
  and registered as a draft: 30 nodes — seven regions on the full image, each followed by a
  DECIDE; one RECORD; verifier V1, final check F1; four triggered pleural zooms; four
  advised lung zooms and an advised classifier second read for the heart. Worst case 33
  calls, reserve at START 19. The call cap is still `"<set from P0>"`, so B5 fails until P0.
- **Decision 0012**: seed-graph design D1–D13 with evidence, clinical sign-off items and
  open items O1–O6.
- **Template manifest** `graphs/templates.txt` and `validation.load_template_ids`; the
  template naming convention is part of B7 (decision 0009 amendment).
- **Draft classifier table** `config/classifier_table.yaml` (cardiomegaly only, threshold
  0.5 as a placeholder, `DRAFT(spec§20#39)`) and `executor.runners.load_classifier_table`.
- **Scripted backends** in the package: `chestxpg.backends.scripted` and
  `chestxpg.executor.scripted` (decision 0007 amendment).
- **`backend_kind`** in the run manifest config; summaries of scripted runs are headed
  **SIMULATED (scripted backends)** (decision 0011 amendment).
- **Demo run** `scripts/demo_run.py`: five scripted studies through the seed graph with a
  demo-only cap, written to `runs/demo-<timestamp>/` (never committed). SIMULATED; not
  results.
- Repository `README.md` with a decision index; this changelog.

### Fixed
- B5 counts a DECIDE as 2 calls only when it has an OPTION edge (decision 0009 amendment).
- B5 counts every triggered side trip of an ASSESS_REGION node; it previously counted one
  (decision 0009 amendment).
- The trace overlay follows consecutive triggered side trips instead of reporting them as
  missing edges.

### Changed
- CI renders `graphs/*.json` except the registry index `_index.json`.
- Package version 0.2.0.

## [0.1.0-graph-core] — 2026-10-20 (tag `v0.1.0-graph-core` on `607f9e4`)

The deterministic graph core, on stub backends, with no data, models or network access.

### Added
- **Phase 0 interfaces**: graph, state and evidence models; model protocols and stubs;
  module boundaries and enum placement (decisions 0001–0003).
- **Vocabulary** loader and validator, question sets, region output schemas, inverse map
  and hash (decision 0004).
- **Condition language**: restricted parser and evaluator over state and budget
  (decision 0006).
- **Graph files and registry**: canonical JSON, graph hash, lineage, draft and frozen status
  (decision 0008).
- **Evidence-record rules** R1–R7, bilateral merge, `study_normal`, writable negatives
  (decision 0005).
- **Validator**: invariants I1–I4, structural checks B1–B9, worst-case call check B5,
  draft edge-text linter B8, `validate_and_freeze`, one invalid fixture per check
  (decision 0009).
- **Executor**: control loop, triggered side trips, DECIDE two-step (guidance LLM and
  controller), budget reserve for guaranteed steps, failure handling (decision 0007).
- **Node runners**: quality check, region assessment with per-item parsing, zoom, probe,
  second read, record, verifier variants, report writer with code template, final-check
  variants; end-to-end studies (decision 0010).
- **Run logging**: JSONL per-call, per-study and per-decision logs, run manifest, process
  measures, `python -m chestxpg.tracing summarize` (decision 0011).
- **Visualisation**: graph to Markdown/Mermaid, trace overlay, structural diff,
  `python -m chestxpg.viz`.
- CI: tests, integrity tests, coverage floor 80%, spec checksums, graph render and release
  on milestone tags.
