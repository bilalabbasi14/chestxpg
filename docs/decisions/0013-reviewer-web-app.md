# 0013 — Reviewer web app (Stage 1) and per-step trace records

- **Date:** 2026-10-20
- **Status:** draft
- **Spec:** §4.1, §4.3, §5.2, §8.1, §10.4, §12.3, §13 items 1, 3, 4 and 5, §14 M11; decisions 0002,
  0007, 0008, 0010, 0011, 0012

## Context
§14 M11 (optional) asks for a reviewer interface: "image, trace, evidence, report,
disclaimer; read-only". A supervisor, examiner or reviewer should be able to inspect every
step of the procedure: what the graph is, what each study did, what each model was asked and
answered, how evidence was recorded and resolved, and how each report sentence traces to
evidence.

Today the pipeline writes JSONL logs (decision 0011) and a Markdown trace per study
(`chestxpg.viz`). Both are complete but hard to follow for anyone who does not read the
code. The study record holds the path and the **final** state only, so nothing shows how
the evidence changed at each step.

This record fixes the design of the app and the one pipeline addition it needs (per-step
trace records). The app itself is built in later steps (see Build plan); only the step
records are implemented with this record.

## Decision

### Principles
- **W1 — Read-only.** The app displays artefacts the pipeline wrote. It never runs models,
  edits graphs or changes logs (§14 M11 "read-only").
- **W2 — Same source of truth.** The backend uses the repository's own loaders
  (`load_graph`, `GraphRegistry`, `validate`, `load_template_ids`, `load_run`, `summarize`).
  It computes nothing the pipeline does not already define, so what the app shows is what
  the research reports.
- **W3 — Honest labelling.** Every page shows "Research use only — not a diagnostic device"
  (§13 item 1). Runs with `backend_kind: scripted` (decision 0011 amendment) show
  **SIMULATED** prominently; draft graphs show **DRAFT**. Neither badge can be dismissed.
- **W4 — Local by default.** The app binds to localhost unless explicitly configured.
  Public hosting only ever serves simulated or licence-cleared runs (Data governance).
- **W5 — Grows with the research.** Each stage adds views once the research produces the
  artefacts they show; nothing is built ahead of data that does not exist.

### Stages
| Stage | When | Adds |
|---|---|---|
| **S1 — Graph and run review** | Now (no data needed) | Graph explorer, validation panel, graph diff, run list, study playback, report view with sentence → evidence links, summary dashboard |
| **S2 — Images** | After M0 (IU X-Ray) and P0 (real VLM) | The radiograph with region and crop overlays per step; real model runs |
| **S3 — Evolution** | After M7 | Rounds timeline, accepted and rejected edit sets with reasons, seed → evolved diff, gate statistics, rejection memory |
| **S4 — Comparison and audit** | Analysis stage (M10) | Side-by-side arms for one study; optional reviewer annotation for the human audit (§10.4), only after the ethics question is answered (§13 item 5) |

S1 is specified here in full; S2–S4 are outlined only so that S1 does not block them.

### S1 views
1. **Graph explorer.**
   - Interactive graph (pan, zoom, fit) laid out top to bottom in backbone order. Node shapes
     and colours by role match the Markdown renderer (START/END, backbone, DECIDE, optional
     checks). Edges are styled by relation (NEXT solid; TRIGGERS and OPTION distinct;
     conditional edges marked).
   - A node shows all its fields (type, covers, input, template, variant, crop, concept, k,
     max_calls); an edge shows its relation, full condition, guidance and pitfalls text.
   - Header: graph ID, parent, canonical hash, status, vocabulary version and hash, budget
     (placeholders shown as written), coverage list.
   - **Validation panel:** `validate()` against the registered vocabulary and template
     manifest, each check I1–I4 and B1–B9 as passed, failed or skipped with messages and
     locations; selecting a failure highlights its node or edge. A placeholder-cap B5
     failure is labelled "expected until P0" (decision 0012).
   - **Worst-case calls and reserve** from the shared cost table (decision 0009), labelled
     as bounds, not realised calls.
2. **Graph diff.** Two registered graphs (later: seed vs evolved); nodes and edges coloured
   added, removed or changed, with a field-by-field change list (the `viz` diff logic).
3. **Run list.** Every run folder under a configured runs directory: run ID, date, graph,
   arm, split, code version, number of studies, the `backend_kind` badge, log problems.
4. **Study playback** (the central view). The graph with the study's path; a step slider
   and next/previous buttons move along the path. The **step panel** for the selected step:
   - node and outcome; calls used; calls remaining and the reserve;
   - the model calls made at that step: template ID, request summary, raw output
     (collapsible), parsed answer, status, latency and tokens;
   - the evidence after the step as a diff against the previous step: entries added or
     changed (concept, assertion, side, zone, region, source node, support);
   - conflicts raised or resolved, with type (advisory types, decision 0011, shown apart);
   - failures recorded, with code and cause;
   - at a DECIDE: admissible actions, advice text, suggested and chosen action, adherence
     and discarded-advice flags (the per-decision log, §12.3).

   A **region status strip** shows each region pending, assessed or not_assessed as the
   playback advances. Reruns (§5.2) show each attempt; the final attempt is the default.
   Runs without step records fall back to path plus final state, and say so.
5. **Report view.** Final report sentences tagged finding, negative or limitation;
   selecting a sentence highlights the entries it cites (from S2 also their regions on the
   image). Report versions are selectable; final-check results per check; removed sentences
   with their reason; the `study_normal` value.
6. **Summary dashboard.** The run's `summary.json`: each process measure with numerator and
   denominator (decision 0011), grouped as coverage and traceability, failures and forced
   templates by cause, conflicts (handled vs advisory), guidance (adherence, discarded
   advice) and cost. No reference-based measures in S1: none exist in the logs.

### Architecture
| Component | Technology | Role |
|---|---|---|
| Backend API | FastAPI, in `src/chestxpg/webapi/` | Thin read-only layer over the existing loaders; serves JSON |
| Frontend | React + TypeScript + Vite; graph drawn with React Flow (`@xyflow/react`), in `webapp/` | All S1 views |
| Data | Existing files only: the `graphs/` registry and template manifest, `runs/<run>/` folders, the vocabulary | No database in S1 |

Interactive graph playback is what a Python-only dashboard handles poorly; starting on the
final architecture avoids a rewrite before S2. The backend stays small because the loaders
exist.

**API**, read-only, versioned under `/api/v1`:

| Endpoint | Returns |
|---|---|
| `GET /graphs` | Registry index: ID, parent, hash, status |
| `GET /graphs/{id}` | Graph JSON and header fields |
| `GET /graphs/{id}/validation` | `validate()` result with locations; worst-case calls; reserve |
| `GET /graphs/diff?old=&new=` | Structured diff |
| `GET /runs` | Run list with manifest fields, `backend_kind`, log problems |
| `GET /runs/{run}` | Manifest and summary |
| `GET /runs/{run}/studies` | Study hashes with an outcome overview |
| `GET /runs/{run}/studies/{hash}` | Study record: path, final state, report versions, failures |
| `GET /runs/{run}/studies/{hash}/steps` | Step records with their calls and decisions joined |
| `GET /meta` | App version, code version, vocabulary hash, disclaimer text |

- No write endpoints. Path parameters are checked against the registry's safe-ID rule
  (decision 0008) and the list of run folders; no file path is ever taken from a request.
- Response models are built from the existing record models where possible. The frontend's
  TypeScript types are generated from the OpenAPI schema, so both sides share one contract.
- Run with `uv run python -m chestxpg.webapi --runs runs/ --graphs graphs/` and the Vite dev
  server in `webapp/`, or a built frontend served by the API.

**Testing and CI.**
- Backend: pytest against fixture graphs and a demo run written into `tmp_path`; every
  endpoint, path-safety rejections, and a read-only check (no file changed by requests).
- Frontend: type check, lint, unit tests for data transforms (e.g. step-delta replay), and
  one end-to-end smoke test that loads the demo run and steps through a study (Playwright).
- CI: a separate frontend job (install from the lockfile, type check, lint, test, build);
  backend tests run in the existing Python jobs.

**Dependencies, to be added in later steps** (each needs approval when its step starts;
none is added with this record): FastAPI; an ASGI server (uvicorn); the frontend toolchain
(Node.js, Vite, React, TypeScript, React Flow, an OpenAPI-to-TypeScript generator, a linter,
a unit-test runner and Playwright).

### Per-step trace records (implemented with this record)
Playback needs the state as it changed at each step; the study record (§12.3 per-study log)
has only the final state. The addition is in `chestxpg.tracing` and is additive.

**Record.** A new record type `step` in `steps.jsonl` (`StepRecord`), with `run_id`,
`study_hash`, `attempt`, `kind`, `step`, `node_id`, `outcome`, `calls_used`,
`budget_remaining` and a `delta`:
- `kind: "study_start"` opens every attempt and carries the full initial state (every
  coverage-list region pending, decision 0006). It is logged, not rebuilt from the final
  state: rebuilding would copy the executor's initialisation rules into `tracing`, which sits
  below the executor (decision 0002), and the two could drift without any test noticing.
- `kind: "node"`, one per executed step (path step), holds every change from the start of
  that node to the start of the next node or the end of the attempt. Executor bookkeeping
  after a node's own result belongs to its step: marking a region `not_assessed` after a
  failed read, a `budget_floor` for a refused triggered check, the forced template after
  budget exhaustion, `study_normal` at the end.
- `kind: "study_end"`, one per study after the last attempt, holds the changes the executor
  makes outside any step: the `system_fail` record prepended after a recovered rerun, the
  empty report after two failed attempts (§5.2), and anything a node changed before it
  failed without completing its step.
- `attempt` numbers the attempts (§5.2 reruns once). Steps restart at 0 in each attempt.

This goes beyond "one record per executed step" on purpose. Without `attempt` and
`study_end`, a rerun or the empty-report path cannot be replayed exactly, and an inexact
replay would make playback show a history the study did not have.

**Delta.** Exact replay needs more than the evidence. A delta holds:
- evidence entries added, changed (entry ID, before, after) and removed;
- conflicts added and updated (by position, before and after; conflicts have no ID);
- failures added, each with its position (the recovered-rerun `system_fail` goes first);
- regions changed, added or removed (region, full region state before and after, so status
  changes and the queried and not-assessed concept lists are both shown);
- the path step;
- the budget after the step (calls used and reserved, tokens);
- the report, report versions, image quality and derived values, each before and after
  when changed (a final-check repair replaces the last report version).

A change a delta cannot express (an identity field, reordered or removed conflicts,
removed failure records, reordered evidence or regions) is an error
(`delta_unrepresentable`), never dropped. Tracing errors abort the run; they are never
recorded as study failures. The error names the study, attempt, step and node.

**Budget fields.** `calls_used` is the study's calls so far; `budget_remaining` is exactly
`max_calls − calls_used`. The reserve for guaranteed steps is in the budget snapshot
(`calls_reserved`), so the app can show both.

**Emission.** The executor sends step records through an optional tracer method. The
`Tracer` protocol is unchanged; `StepTracer` extends it with `log_step`. A tracer without
the method still works, and the executor then computes no deltas. `JsonlTracer` implements
it.

**Reading and replay.** The log schema becomes 2 (decision 0011's `log_schema`). `load_run`
reads schema 1 and 2 runs, and reads `steps.jsonl` when present; a run without it reports
`steps = None` (no error). `tracing.replay` applies deltas to a state, checking every
"before" value; `replay_study` starts from the final attempt's `study_start` record.

**Integrity test.** For every end-to-end study, every seed-graph study, every executor unit
scenario and every demo-run study, replaying the step records reproduces the logged final
state exactly (model equality and identical canonical JSON). A mismatch means the deltas are
incomplete; the deltas are fixed, never the test.

### Data governance and hosting
| Rule | Reason |
|---|---|
| Bind to localhost by default; no authentication in S1 | Local review only |
| A public demo serves only runs with `backend_kind: scripted`, or IU X-Ray runs once the IU licence is confirmed | The IU licence terms are not yet recorded (§8.1, §12.4 release, §14 M0) |
| MIMIC-CXR images, reports or derived logs are never served from a publicly reachable deployment | PhysioNet data use agreement (§13 item 3) |
| Logs containing report text are dataset-derived and follow the dataset's rules; run folders are never committed | §13 item 4; decision 0011 |
| Hashed study IDs only | §4.1; decision 0011 |
| Every page shows the research-use disclaimer; SIMULATED and DRAFT badges are not dismissible | §13 item 1; W3 |

### Build plan (Stage 1)
Each step is one branch and pull request.

| # | Step | Depends on |
|---|---|---|
| 1 | This decision record; dependency approval | — |
| 2 | Per-step trace records and the replay integrity test | 1 |
| 3 | Backend skeleton: settings, `/meta`, `/graphs`, `/graphs/{id}`, validation, diff; path safety; tests | 1 |
| 4 | Backend run endpoints including steps; tests on a demo run | 2, 3 |
| 5 | Frontend skeleton: layout, disclaimer and badges, API client from OpenAPI types; CI job | 3 |
| 6 | Graph explorer, validation panel, diff view | 5 |
| 7 | Run list and summary dashboard | 4, 5 |
| 8 | Study playback and report view with sentence → evidence links | 4, 6 |
| 9 | End-to-end smoke test on the demo run; README section; release tag | 6–8 |

### Open questions
| # | Question |
|---|---|
| Q3 | Where is a public demo hosted, if at all, and by whom? (Affects Data governance only.) |
| Q4 | IU X-Ray licence: confirm the terms before S2 serves images or report text (§8.1, §14 M0). |
| Q5 | Does the S4 reviewer annotation need ethics review at the institution? (§13 item 5) |

## Alternatives considered
- **Streamlit (Python only) for S1** — less code now, but interactive graph playback is
  poor and S2 would need a rewrite. It stays the fallback if the frontend toolchain proves
  too costly to maintain.
- **Rebuild per-step state from path and calls** — would re-run node logic outside the
  executor and could disagree with what the executor did. Logged deltas plus an exact
  replay test are checkable.
- **Full state snapshot per step** — simpler to replay, but repeats the whole evidence list
  at every step; deltas are what the step panel shows anyway.
- **Rebuild the initial state from the final state** — rejected (see `study_start` above).

## Consequences
- **What would count against this design:**
  - replay cannot reproduce the final state exactly: the deltas are incomplete; fix the
    tracing addition before building playback on it;
  - the frontend toolchain costs more maintenance than the team can afford: fall back to
    Streamlit for S1 and revisit before S2;
  - reviewers find playback harder to follow than the Markdown trace: the Markdown trace
    stays the canonical artefact and the app is an aid.
- A new state field must be covered by the step delta (or raise `delta_unrepresentable`);
  the replay integrity test then fails until it is.
- The record models gain `StepRecord`; decision 0011 gets an amendment for schema 2,
  `steps.jsonl` and `CallRecord.attempt`.

## Amendments

### 2026-10-20 — Backend API (build step 3–4): implementation choices
**Package.** `src/chestxpg/webapi/` sits above every other module (it imports the graph
registry, `validation`, `executor`, `tracing` and `viz`; nothing imports it). `Settings`
fixes the runs directory, graphs directory, vocabulary, template manifest, host, port, CORS
origins and code version at start-up; the data files are read on first use, so the app and
its OpenAPI schema can be built without them. CORS allows `GET` from the configured origins
only (default: the Vite dev server, `http://localhost:5173`).

**Shared logic, no copies** (W2). The API needs values the pipeline computed but did not
expose; each is now a public function that the existing code path also uses:
- `viz.graph_diff(old, new) -> GraphDiff`: the structural diff as data. `render_diff` is
  rebuilt on it (its output is byte-identical for every pair of fixture and seed graphs).
- `validation.worst_case_calls(graph)`: B5's walk and cost table for one graph (None when
  B5 cannot walk it). `validation.PLACEHOLDER_CAP_MESSAGE` is the start of B5's
  placeholder-cap message, used by B5 itself and by the API.
- `executor.reserve_at_start(graph, vocabulary)`: the executor's reserve at START (Q1,
  decision 0007; None for a graph the executor refuses).
- `Vocabulary.version`: the file's `metadata.version` as written (None when absent), for
  `/meta`'s `vocabulary_version` (added with the frontend skeleton, build step 5).
- `tracing.measure_run(run_dir, vocabulary=)` and `tracing.measure_log(run, vocabulary=)`:
  the process measures without writing `summary.json` / `summary.md`; `summarize` is
  `measure_run` plus the writes.

**Validation endpoint.** Every check I1–I4, B1–B9 in order, as `passed`, `failed` (with
each message and location) or `skipped` (with the reason), plus the call cap as written,
`worst_case_calls`, `reserve_at_start` and a note that both are bounds. A B5 failure whose
cause is an unset (placeholder) cap carries `reason: "placeholder_cap"` (decision 0012:
the seed's only failure until P0); any other B5 failure has no reason.

**Path safety.** A graph ID must pass the registry's safe-ID rule (decision 0008) and be
registered; `/graphs/diff` is declared before `/graphs/{graph_id}`, so "diff" is never read
as an ID. Every rejection is `404` with no file-system detail; a missing query parameter is
FastAPI's `422`.

**Runs.** A run is a folder name, accepted only if it is an immediate child of the runs
directory (one path segment, no leading dot, not a symbolic link) holding `manifest.json`;
a study hash must be 64 lowercase hex and belong to the run. The run list shows every such
folder with its manifest fields, `backend_kind` (with `simulated` for `scripted`), the
number of studies, whether step records exist and the log problems; a run that cannot be
read is listed with its error. The run detail computes the measures on request with
`measure_log`, checking the vocabulary only when it is the run's (same hash); nothing is
written.

**Steps** (playback). Step records are keyed by (attempt, kind, step): `study_start`,
`node` and `study_end` records share step numbers, and a rerun repeats them.
- **Calls** carry `attempt` (decision 0011 amendment) and join on (attempt, step) to the
  `node` record of their node.
- **Decisions** carry `attempt` too (decision 0011 amendment) and join on (attempt, step,
  DECIDE node). A decision from a log written before that field (attempt None) joins to the
  next `node` record, in log order, with its step and DECIDE node: both files are written
  in execution order, so a rerun's repeated steps are told apart by position. A decision
  with an attempt never falls back to log order.
- Anything that does not join is returned as `unjoined_calls` / `unjoined_decisions`
  (empty for every run the tests write), never dropped.
- **State after each step**: each attempt replays from its own `study_start` (the logged
  initial state) with `tracing.apply_delta`; `study_end` applies to the final attempt's
  last state. `replay_matches_final` compares `replay_study` with the study record's final
  state; a replay error is reported, not hidden.
- A run without `steps.jsonl` (log schema 1) returns `available: false` with a note, so the
  frontend falls back to the path and the final state.

**Production serving** (build step 9). `python -m chestxpg.webapi --serve-frontend
webapp/dist` serves the built app and the API from one server (same origin, so no CORS is
needed): files of the build folder as they are, `index.html` for every other app route
(single-page app fallback), GET only. Paths under `api/` are never answered with the app,
so `/api/v1` is unchanged; a path with a parent segment, backslash, drive colon or NUL is
404, and a resolved file must lie inside the build folder. The route is left out of the
OpenAPI schema. Binding, the non-localhost warning and the read-only rules are as for the
API alone; a folder without `index.html` is refused at start-up.

### 2026-10-28 — New process measures on the summary dashboard
The dashboard rule is unchanged (every summary field shown once, in one group). The groups
now also hold the measures added by decision 0011's amendments of 2026-10-28:
- **failures:** failures per node, `budget_floor` per decision node with the DECIDE visit
  counts, `budget_floor` per trigger edge, and the checks of the code template's output
  (`template_check_failed` rate and counts by check);
- **conflicts:** cross-region side inconsistency, per study and per concept, in its own
  block, since it is not a verifier conflict type;
- **guidance:** the guidance-call rate and guidance calls per study;
- **cost:** wall-clock time per study, next to latency, which is labelled as the sum of
  call latencies.

**Tests:** `webapp/src/run/measures.test.ts` places every field of the regenerated API
schema in its group.

### 2026-11-10 — Smoke-test runs are listed, not measured
The API never asks for a smoke-test run's measures (split SMOKE; decisions 0011 and 0016
amendments). The run list shows such a run with its manifest fields and an `error` saying it is
not measured; `GET /api/v1/runs/{run}` answers 409; its studies and steps are served as for any
run. The schema change is the new `Split` value and `MeasureSummary.smoke_test`; the OpenAPI
export, the generated types and the fixtures are regenerated.

### 2026-11-13 — Measure rows after the writer model is removed (spec v0.7.3 W-1)
- **The failures section:** the block "Checks of the code template's output" is now "Code
  checks of the kept report". It shows the `final_check_failed` rate (studies with a report)
  and the counts by check.
- **`forced_template` by cause:** shows `budget` and `unknown`.
- **Regenerated:** the OpenAPI export, the generated types and the fixtures (decision 0011
  amendment 2026-11-13).

### 2026-11-17 — Classifier table option; SECOND_READ labels (decision 0019)
The API validates SECOND_READ targets against the classifier table: `--classifier-table`
(default `config/classifier_table.yaml`). The graph view's node labels show a SECOND_READ's
`concepts`, as the Markdown render does.

### 2026-12-08 — Showcase images, the crop view and the live start
The showcase pages (Demo Cases and Live Demo) replay the five SIMULATED scenarios of
`scripts/demo_run.py`. Their bundles named a full image and two crops per case, but no image
was ever added, so the image panel stayed empty.
- **Images:** each case shows one public, non-MIMIC frontal radiograph from NIH ChestX-ray14,
  chosen to illustrate its scripted finding: the NIH label, a PA view, the side checked by eye,
  and the dataset's radiologist box where it has one. `scripts/prepare_showcase_images.py`
  converts them to JPEG and cuts the hemithorax crops with the pipeline's own crop geometry
  (`hemithorax_box`; Spec v0.7 §3.2). `webapp/public/demo/image-sources.json` records each
  image's NIH file, labels and view. MIMIC-CXR images are never shown in the app (Spec v0.8
  §13).
- **Credit and wording:** every image carries the credit the dataset asks for (a link to the
  NIH download site, the CVPR 2017 citation and the NIH Clinical Center as provider). It also
  says the findings are scripted, not read from the image.
- **Crop view:** the viewer showed a crop only for node ids containing `zoom_left` or
  `crop_left`, which no seed node has. It now reads a ZOOM node's `crop` from the graph, or
  the side from its id (`zoom_<concept>_<side>`) where the page has no graph. An image that
  fails to load shows "Image not available".
- **Live Demo:** with scripted backends the page shows the scenario's case image, which
  follows the selected or latest step. Two faults stopped every live run. The start handler
  ran in a worker thread with no event loop; it is now async, on the server's loop. The graph
  was validated before its DEMO-ONLY cap was applied, so the placeholder cap always failed B5;
  scripted runs now validate the copy that runs. With a real model the page shows no image,
  because the model reads from the server's images folder, which the API does not serve.
- **Tests:** `tests/integration/test_showcase_assets.py` (every named image exists as a JPEG,
  the crops are the image halves, the provenance file matches the script);
  `tests/unit/webapi/test_live.py` (a scripted live run starts and completes); the frontend
  tests `stepFocus`, `imageCredit` and `liveScenarios`.

### 2026-12-08 — The Live Demo shows the run's report
The server already sent the finished study record, report included, as a `study` event at the
end of each live run, but the page ignored it. The page now keeps it and shows a report panel
under the steps: while the run goes, it says the report is written in code from the evidence at
the generate_report step; when the run finishes, it shows every sentence with its kind and the
final-check results; a run that stops early says there is no report. The showcase report
component now colours sentences by kind (its keys were upper case; the record's kinds are
lower case). **Tests:** `webapp/src/showcase/liveReport.test.tsx`; `tests/unit/webapi/test_live.py`
checks that the event stream ends with the study record and then `done`.

### 2026-12-08 — Demo case cards show their image
The Demo Cases gallery drew a fixed grey box reading "Chest X-ray preview" on every card and never
used the manifest's `imageUrl`, though a card image style existed. Each card now shows its case's
X-ray (the placeholder reads "Image not available" only if the image fails to load), and the
gallery carries the NIH ChestX-ray14 credit in the plural. **Tests:**
`webapp/src/showcase/demoGallery.test.tsx`.

### 2026-12-09 — The scripted Live Demo pauses one second per step
A scripted live run paused a fixed 0.3 s after each step (and so did a real-model run), so its
24 or so steps went by in about 7 s, too fast to follow. The pause is now the setting
`live_step_delay_s` (default 1.0 s, never negative; CLI `--live-step-delay SECONDS`), so a
scripted run takes about 24 s. It applies to scripted runs only: a real-model run sets its own
pace and is no longer slowed. The pause changes only when events reach the page, not the run's
records. **Tests:** `tests/unit/webapi/test_live.py` (a scripted run takes at least one pause per
step; the default and the lower bound); `tests/unit/webapi/test_cli.py` (the CLI option).

### 2026-12-09 — A showcase case with several findings; card findings from the report
Every demo report showed one finding at most, and none showed a zone, so the demo never showed
most of the sentence forms the code writer uses. A sixth, showcase-only case,
`multiple-findings`, scripts three findings: a definite left pneumothorax (upper zone), a
probable left pleural effusion and possible left lower-zone atelectasis. Its report reads
"Possible left atelectasis in the lower zone. There is left pneumothorax. Probable left pleural
effusion." followed by four negatives. The pneumothorax sentence states no zone because the
left-lung yes/no answer it also cites carries none. That is the writer's existing rule (0010:
a sentence takes the zone of its sided entries only if they agree), not a demo choice. The
same holds for any of the six yes/no findings whose yes/no answer joins its sentence, which is
why the zones were not added to the consolidation and pneumothorax seed cases: the writer
would drop them.
- **Image:** the pneumothorax case's NIH radiograph (00001248_038), whose NIH labels list
  atelectasis, effusion, infiltration and pneumothorax. The dataset's radiologist box places
  the pneumothorax in the left upper zone. The effusion side and the atelectasis side and zone
  were chosen by eye, not by a clinician. The images are copies of that case's files, made by
  the same processing.
- **Where:** `SHOWCASE_SCENARIOS` in the demo run script (kept out of `SCENARIOS`, so the seed
  corpus of decision 0012 stays five studies; `run_demo` takes a `scenarios` argument), the
  same scenario in the live API (`multiple`), and the Live Demo's scenario list.
- **Card findings:** a gallery card listed hand-written findings, some of which no report
  said (for example "Blunting of left costophrenic angle"). It now lists its report's finding
  sentences as the run wrote them.
- **Tests:** `tests/unit/webapi/test_live.py` (the case's exact report; the live scenarios equal
  the demo run's); `tests/integration/test_showcase_assets.py` covers the new case's images and
  provenance; `webapp/src/showcase/liveScenarios.test.ts`.

### 2026-12-09 — Real-model live runs: the frozen graph, TEST's settings, a chosen image
A live run with a real model (`--model-config`) could not start from the page. The page names
no graph, so the server took the draft seed, whose call cap is the placeholder, and only
scripted runs get the DEMO-ONLY cap, so validation refused every real-model run (B5). The runner
also used the code defaults (quality flags `hedge`, no OTHER placeholder words), not arm D's
TEST settings, and the page could not choose the image: the run read the folder's first image
in hash order. Now:
- a real-model run uses the frozen seed `seed-v1` with its own cap (29), advisory quality flags
  and the OTHER placeholder words of `config/other_text.yaml`, as PILOT and TEST did. The
  template set is the one the server is started with; the frozen one is
  `config/templates/region_v8.yaml`. Scripted runs keep the draft seed, the DEMO-ONLY cap and
  the defaults, so the demo bundles are unchanged;
- `GET /live/images` lists the server's images (reference and file name; none with scripted
  backends). The Live Demo page shows an image picker instead of the scenario list in model
  mode and sends the chosen image; the server refuses an image it does not have (400). The page
  still does not show the image, since the API does not serve the images folder;
- the folder is the researchers' choice at start-up. For a demo it holds public, non-MIMIC
  images; nothing in the app shows them.
- **Tests:** `tests/unit/webapi/test_live.py` (with stand-in model backends: a run uses the
  frozen graph, advisory quality flags and the OTHER words; the image list; an unknown image is
  refused); `webapp/src/showcase/liveImages.test.ts` (the run request names the image).
