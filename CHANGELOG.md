# Changelog

Milestone releases of the ChestXPG graph core. Versions are tagged on `main` after merge
(`v<version>`); the CI release job attaches the rendered graphs and graph files. Everything
is a draft until the vocabulary and the seed graph are frozen (spec §6 step 1, M2b).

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
