# 0021 — Arm B, the no-graph agent

- **Date:** 2026-11-25
- **Status:** draft (wording tuned on PILOT, at most three rounds; then frozen)
- **Spec:** v0.8 §9.1 (arm B), §9.2, §9.3 (budget matching), §9.4 (prompt-effort parity),
  §20 #27 (generic tool descriptions); B2.42

## Context
Spec §9.1 defines arm B as the same VLM, guidance LLM, controller, tools, shared templates and
call cap as arm D, run as "VLM draft -> loop of decision steps -> revise", with generic advice
from tool descriptions and no coverage invariants, evidence record, verifier or vocabulary.
The spec does not fix the loop's stopping rule, what the tools return, whether the revision
sees the image, or how the controller names a zoom's finding. Researcher decision 2026-11-25
(M4-B) settled these.

## Decision
**Procedure** (`src/chestxpg/arms/agent.py`, `run_agent`), per study:
1. The draft: the VLM's free-text Findings from the full image, with arm A's text
   (`arm_b_draft_v1`); rerun once after a failure, as arm A.
2. Decision steps while the calls left pay a step (guidance and controller), a tool and the
   revision. The guidance LLM gets the tool descriptions, the draft and the check results so
   far (`arm_b_guidance_v1`), with arm D's advice cap; advice that asserts a finding is
   discarded by arm D's own check (`asserts_finding` on the vocabulary's terms, passed in).
   The controller (`arm_b_controller_v1`) chooses `zoom_left`, `zoom_right`, `second_read`
   or `finish`, and names the finding for a zoom. An inadmissible choice, or a zoom without a
   finding, is `invalid_choice` and ends the loop (arm D falls back to proceed); a failed
   controller call ends it too; a failed guidance call gives empty advice.
3. A zoom asks the VLM about the named finding on that hemithorax's crop (`arm_b_zoom_v1`, the
   zoom question with arm B's own text), answered with arm D's assertion values; no retry, an
   unusable reply is "no usable answer" (`parse_fail`). The second read is the classifier on the
   full image: each label of the classifier table with its probability and its PILOT threshold.
4. The revision, only if a tool ran: the VLM with the full image, the draft and the results
   (`arm_b_revise_v1`). `DRAFT(spec§9.1)`: the revision sees the image (the spec names the VLM
   for it). A failed or empty revision keeps the draft.

**Cap.** 9, arm D's mean realised calls on PILOT (8.92, M3 acceptance run), every call counted,
failed ones too (§9.3). With 9, at most two tools run: 1 + 2 x 3 + 1 = 8 calls.

**Shared with arm D, passed in** (`AgentRules`, built by `scripts/run_pilot.py`): the cap, the
crop names, the classifier thresholds, the advice cap, `asserts_finding` and
`suggested_action` (now exported by `chestxpg.executor`). `arms` still imports only
`backends`, `tracing` and `enums` (decision 0002).

**Backend types** (`backends/types.py`): arm B's requests are subclasses of the graph arms'
(`AgentZoomRequest`, `AgentGuidanceContext`, `AgentControllerContext`,
`AgentRevisionRequest`; `AgentControllerResponse`), carrying the draft, the check results
(`ToolResult`, `ClassifierReading`) and the zoom's finding text. Arms D/F keep their types, so
their prompts and logged input hashes are unchanged. `models/fields.py` renders the results with
the arm-B set's fragments (no prompt text in code); the controller's schema names the finding
for arm B only (`agent_controller_schema`, `parse_agent_controller`).

**Templates.** `config/templates/arm_b_v1.yaml` extends the draft base set and adds arm B's five
templates and fragments (tool descriptions, result lines); the set frozen for arm D at M3 is
unchanged. `graphs/arm_templates.txt` lists the five IDs as active.

**Logs.** A run directory of its own files: `agent_manifest.json`, `agent_calls.jsonl` (every
call, with its kind and step), `agent_steps.jsonl` (advice, suggested action, choice, result)
and `agent_studies.jsonl` (draft, final Findings, revised or not, tools, totals).
`scripts/run_pilot.py --arms B` runs it (the default arms stay D and A) and prints counts only;
`export_generated` exports its final Findings for scoring.

## Alternatives considered
- **New fields on the graph arms' request types** — would change arm D's logged input hashes.
- **The revision as a text-only call** — the spec names the VLM; the image keeps the revision
  on the same footing as the draft.
- **Tool results formatted in the arm module** — prompt text would live in code (hard rule 3).
- **A zoom retry, as arm D's region reads** — not needed for a free-text finding; every failed
  call still counts against the cap.

## Consequences
- With the cap 9, arm B's realised calls are at most 8; whether they fall within 10% of arm D's
  8.92 on PILOT (M4's check) is measured, not assumed.
- Prompt-effort time for arm B is logged per round (§9.4); arm B's set is frozen after its
  PILOT rounds, before any TEST run.

**Tests:** `tests/unit/arms/test_agent.py`, `tests/unit/models/test_agent_fields.py`,
`tests/integration/test_run_pilot.py`, `tests/integration/test_export_agent.py`,
`tests/integration/test_template_library.py`, `tests/unit/validation/test_templates.py`.

### Amendment 2026-11-25: round 1 and the cap

After round 0 on PILOT 1–50 (researcher decision 2026-11-25, M4-B-cap):
- **Controller wording** (`arm_b_controller_v1`): the finding instruction names the zoom
  actions. Round 0: the controller chose `zoom_right` 28 times, always with an empty finding.
- **The second read once per study**: after it has run it is no longer an admissible action
  (its output cannot change; round 0 ran it twice in 19 studies).
- **The cap is 11**, not 9. With 3-call steps a cap of 9 allows at most 8 calls, 10.3% below arm
  D's 8.92, so realised calls could not match (§9.3's purpose). 11 pays three tools and the
  revision. A departure from spec §9.3 rule 1 as written, recorded for the v0.8.1 amendment.

**Tests:** `tests/unit/arms/test_agent.py` (second read once; three tools under 11).

### Amendment 2026-11-25: round 2, the guidance lists only the available tools

Round 1 on PILOT 1–50: guidance suggested the second read again after it had run (its tool
list was fixed text), giving 20 invalid choices. The tool descriptions are now one fragment
per tool (`arm_b_tool_zoom`, `arm_b_tool_second_read`, `arm_b_tool_finish`), and
`AgentGuidanceContext.available` lists the actions still admissible, so the guidance sees what
the controller may choose, as arm D's guidance sees only reachable transitions.

**Tests:** `tests/unit/models/test_agent_fields.py`, `tests/unit/arms/test_agent.py`.

### Amendment 2026-11-25: arm B frozen (M4)

Researcher decision 2026-11-25 (M4-B-freeze), after round 2 on PILOT 1–50 (realised calls 10.7
per study against arm D's 8.92, +20%; no invalid choice; the controller followed the suggested
action in 140 of 142 steps):
- **Frozen:** `arm_b_v1.yaml` round 2 with cap 11, pinned by `config/templates/frozen_arm_b.yaml`
  (the set's SHA-256 as round 2 recorded; the files keep their bytes). `scripts/run_pilot.py`
  runs arm B with it, refuses it if the hash differs and records `templates_frozen: true`.
- **Departure from M4's "realised calls within 10% of D on PILOT".** With 3-call steps no cap
  gives arm B 8.92 ± 10% (cap 9 or 10: at most 8 calls; cap 11: 3, 7, 10 or 11). The fair arm B
  uses 20% more calls than arm D, the conservative direction for H2. Realised calls are reported
  per arm, with the spec's fallback for unmatched calls (cost–error curve; the matched-subset
  analysis on TEST, §9.3 rule 2).
- Rounds used: 2 of 3 (§9.4). Round 1 (cap 11, 9.1 calls) was not chosen: its fixed tool list
  made arm B waste 20 steps asking for a tool it could no longer use.

**Tests:** `tests/integration/test_template_library.py` (the pin),
`tests/integration/test_run_pilot.py` (the refusal).
