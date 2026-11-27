# 0024 — Evolution: operation sets, the never-editable guard, the aggregator and the refiner

- **Date:** 2026-11-28
- **Status:** draft
- **Spec:** v0.8 §7.1–§7.3, §14 M7; §20 #5, #12, #45; B2.18, B2.44

## Context
M7 needs the refiner and what surrounds it before evolution can run. The spec fixes the six
operations, their order, the library, the never-editable list and the refiner's inputs (§7.2,
§7.3), and leaves open the refiner prompt and the operation-schema details (§20 #45), the
refiner model (§20 #5), probe attribution inside rounds (§20 #12) and the M7 dry-run threshold.

## Decision
**Operation sets** (`evolution/operations.py`). `{"operations": [...], "rationale": "..."}` with
the six §7.3 operations, checked for shape only. Applied to a copy of the parent: deletions,
then updates, then additions, each in the order given (§7.3). Details fixed here:
- `delete_edge` removes the one edge with that (source, target, relation);
- `delete_node` also removes the edges that touch the node;
- an ASSESS_REGION node's `prompt_template` and `output_schema` are derived from `covers` and
  `input` (the B7 convention); `operation` and `max_calls` are copied from the parent's
  ASSESS_REGION nodes; the refiner never writes them;
- `update_edge` sets only the named fields of `condition`, `guidance`, `pitfalls`; `null`
  clears one;
- any operation that cannot be applied (unknown or duplicate node or edge, an invalid node or
  edge) rejects the whole set; there is no partial salvage, as the set is gated as one unit.

**Never-editable guard** (`evolution/guard.py`, B2.18). Before applying: an update may change
only ZOOM `crop`, `concept`; PROBE `concept`, `k`; SECOND_READ `concepts`; VERIFY_EVIDENCE
`variant`; ASSESS_REGION `covers`, `input`; START, END, GENERATE_REPORT and FINAL_CHECK nodes
are never added or deleted. After applying: the schema version, vocabulary version and hash,
cycle policy, coverage list and budget, every node of a fixed type, and every ASSESS_REGION
node's operation and call limit equal the parent's. Template text, models, decoding, the
vocabulary and evaluator mappings live outside the graph.

**Executable library** (`evolution/library.py`). Read, not listed: ASSESS_REGION (covers, input)
pairs from the template manifest (retry forms dropped); ZOOM and PROBE concepts from the
manifest's `zoom:`/`probe:` templates, active concepts only; SECOND_READ concepts from the
classifier label table; crops, PROBE `k`, verifier variants and relations from the validator's
tables.

**Aggregator** (`evolution/aggregate.py`, §7.2). Gate-rule errors per label from the score rows.
A false finding goes to the `source_node` of each final entry stating a mapped concept (a merged
entry through its `derived_from` entries), else `untraced`; a missed finding to each owner
region of the mapped concepts, flagged `multi_owner` when there are several. Also: optional-edge
usage (admissible, chosen or fired, refused at the reserve), guidance usage per decision node,
check effects, handled and advisory conflicts, `not_assessed` per region, OTHER entries, final
check failures, failures per node, budget-floor hits and calls per node, the last ones from
`measure_log`. Text-free: IDs and counts only (tested).
`DRAFT(spec§10.2)`: check help/harm, which the spec names only, is defined as: a visit *acts*
when its step adds an entry, changes an entry's assertion or side, or adds disagreeing support;
an acting visit is `then_correct` when no gate label of the concepts it acted on is an error in
the final report. Observational.

**Refiner** (`evolution/refine.py`, `models/refiner.py`, `config/templates/refiner_v1.yaml`).
- Input (§7.2): the graph JSON, the library, Σ, the last three rejected sets with their reasons;
  the template adds one factual line per node type on what it can change in a report, read from
  the node runners and the verifier rules (for example, a SECOND_READ alone never changes a
  report, spec v0.7 V7-17).
- Reply: the first JSON object. No JSON, or an invalid set: asked again with the failure's
  code and the schema error's location (never its own reply), at most twice; then the round
  has no edit (`refiner_failed`) and still counts toward K. Guard, applier, structural and lint
  failures are not retried; they go to the rejection memory.
- Model (§20 #5): MedGemma-4B in text mode, temperature 0, the configured 1,024-token output
  cap. The refiner's model is an optional `refiner` setting in the model configuration, so the
  arms' configurations and manifests are unchanged.
- No probe attribution inside rounds (§20 #12).

**Dry run** (`scripts/refiner_dry_run.py`; `run_pilot.py --candidate`). Σ from one seed-v1 PILOT
run and its scores; 12 rounds; the incumbent stays seed-v1 (nothing is gated); valid sets go to
the memory marked "not gated (dry run)". The M7 threshold: at least half of the rounds give a set
that passes parsing, the guard, the applier and the validator. Each valid candidate can be run
on other PILOT studies (`--candidate`: a guarded, validated child of the seed; arm D, PILOT
only) to count the reports it changes. At most two wording rounds, judged on these counts only.
If the dry run fails, the fallback is fixed in advance (§7.3 V72-5): at most three operations
per set; only `update_edge`, adding or deleting ZOOM and PROBE nodes with their edges, and
updating ZOOM, PROBE and VERIFY_EVIDENCE nodes; a different refiner model only if that fails too.

## Alternatives considered
- Partial salvage of a set with one bad operation — changes what was proposed and gated.
- PG's `delete_edges` (every relation between a pair) — less explicit; ours names the relation.
- The refiner writing ASSESS_REGION templates — they are never editable; deriving them keeps
  B7 and the guard simple.
- A new `TextRole.REFINER` — would change every arm's required configuration and manifest.

## Consequences
- The refiner template, the library text and the dry-run outcome are pre-registered (M8).
- The M7 linter's out-of-vocabulary finding terms (§7.4, V7-8) are still to build; until then
  B8 is the linter.
- The evolution loop (gate, per-round log, rejection memory over gated sets) builds on these.

## Amendment 2026-11-28 — Dry-run rounds, the refiner model, and the outcome
- **Round 1** (round 0: every reply was cut off at the 1,024-token cap while listing many
  operations): the prompt asks for at most three operations and one-sentence texts; a reply
  cut off at the cap is retried with the reason `too_long` and its own note.
- **A set that changes nothing** (its applied graph equals the parent, `changes_nothing`)
  counts as `no_change`, not valid, and goes to the rejection memory: the gate could only tie
  it (§7.5 criterion 4). Round 1 had produced twelve such sets.
- **Round 2** (the last): the prompt says every operation must change the graph.
- **The V72-5 restriction** in code (`RESTRICTED`, `restriction_failures`; `--restricted`), as
  fixed before the dry run.
- **The refiner model** (§20 #5): after MedGemma-4B failed both wording rounds and the
  restriction, Qwen2.5-7B-Instruct (revision a09a35458c702b33eeacc393d103063234e8bc28,
  Apache-2.0, bfloat16, the same 1,024-token cap), as the refiner only, with the last wording
  and no new wording round; unrestricted, then restricted.
- **Outcome:** no configuration met the M7 criterion (at least half of the rounds give a set
  that passes every check); none gave a single set that changes the graph and passes every
  check. MedGemma-4B did not hold the output format; Qwen2.5-7B held it but either proposed
  merges outside the template manifest (B7) or restated current values. Evolution is not run
  (spec v0.8 §15, §20 #53: A-0); RQ1 is reported not testable for this reason. The code stays
  as the record of how this was established.
