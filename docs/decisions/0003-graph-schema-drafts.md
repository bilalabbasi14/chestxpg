# 0003 — Graph-schema drafts and open items in the Phase 0 interfaces

- **Date:** 2026-10-19
- **Status:** draft
- **Spec:** §3.1–3.4, §4.1, §4.3, §4.5 (R6), §5.4, §5.5, §7.3, §12.3, §12.4; §20 #10, #22

## Context
The spec leaves several values and field names open that the Phase 0 models must still
type. Each is a placeholder marked `# DRAFT(spec§...): <assumption>` in `src/` (listed by
the CI `integrity` job) or an open item recorded below.

## Decision
**Placeholders.** `Budget.max_calls` and `Budget.reserved_for_guaranteed` are
`int | Placeholder`, where `Placeholder` is a string matching `^<.+>$` (e.g. `"<set from P0>"`).
Integers are strict, so `"40"` is rejected rather than coerced. The §3.1 example is kept as
a verbatim fixture (`tests/fixtures/graphs/valid/spec_3_1_example.json`; an integrity test
compares it with the spec), and a test checks that placeholder values round-trip unchanged
so that B5 can reject them explicitly.

**Node shape.** `Node` is a union discriminated on `type`, one class per §3.2 node type,
RECORD included (§4.4 backbone). Unknown fields are rejected. `GenerateReportNode` has no
`input` field, so a report writer with an image input fails at parse time (I3).
`schema_version` is `Literal["1.1"]`; another version fails to parse. Graph-level fields
have no defaults; only edge text fields (`condition`, `guidance`, `pitfalls`) default to
`None`, and `condition=None` means unconditional.

**Relation and variant are free strings in the model;** their whitelists belong to the
validator (B1). Candidate variant whitelist: V1–V3 (§5.4) and F1–F4 (§5.5).

`Graph.nodes` and `Graph.edges` are tuples; JSON still serialises them as arrays.

**`execute()` returns the final `State`** (which holds the report), a deliberate
difference from the §4.3 pseudo-code (`return s.report`): the per-study log (§12.3) needs
the final state.

**Vocabulary hash.** `Vocabulary.sha256` is the SHA-256 of the raw vocabulary file bytes,
not of the parsed data (§12.4 "vocabulary file hash"). `load_vocabulary` passes the bytes as
`Vocabulary(data, source_bytes=...)`; a parsed mapping cannot reproduce the file hash.

**Interface changes resolving open items 2, 4, 5, 6 and 7** (see below):
- `conditions.evaluate(condition, state, *, budget: Budget)`: budget predicates read usage
  from `state.budget` and the call cap and reserve from the graph's `Budget`.
- `ReportSentence.region: str | None`, required for and only for `kind == limitation`
  (§5.5 traceability: a limitation sentence maps to a `not_assessed` region).
- `State` and `StudyInput`: `run` is set if and only if `arm == F`.
- `EvidenceEntry.derived_from: list[str]` (default empty) and `call_id: str | None`;
  exactly one of `call_id` or a non-empty `derived_from` is set. An R6 bilateral merge is a
  new entry with `derived_from` = its source entry IDs, so both sources stay traceable.
- ZOOM/PROBE template IDs: by convention, derived from the node type and target concept;
  no `prompt_template` field on these nodes.

**DRAFT markers in `src/`:**

| Marker | Location | Assumption |
|---|---|---|
| `spec§3.1` | `graph/models.py` `Budget` | call cap and reserve accept `"<...>"` placeholders until P0 |
| `spec§3.2` | `graph/models.py` `QualityCheckNode` | no fields beyond `id`/`type`; template and `quality_v1` schema fixed by type |
| `spec§7.3 E6` | `graph/models.py` `ZoomNode` | parameter names `crop`, `concept` |
| `spec§7.3 E6` | `graph/models.py` `ProbeNode` | parameter names `concept`, `k`; k ∈ {3, 5} checked by validator |
| `spec§20#22` | `graph/models.py` `VerifyEvidenceNode` | `variant` free string; whitelist V1–V3 in validator |
| `spec§20#22` | `graph/models.py` `FinalCheckNode` | `variant` free string; whitelist F1–F4 in validator |
| `spec§3.4 B1` | `graph/models.py` `Edge` | `relation` free string; spec names only `TRIGGERS` |
| `spec§5.4` | `state/models.py` `Conflict` | conflict `type` free string; no identifiers in spec |
| `spec§3.2` | `state/models.py` `Quality` | four quality fields free strings; `quality_v1` undefined |
| `spec§20#10` | `conditions/language.py` `parse` | predicate set open |
| `spec§20#10` | `conditions/language.py` `evaluate` | budget predicate names and semantics open; usage from `state.budget`, cap from the `budget` argument |

## Open items
1. **Input naming mismatch** — open. Graph nodes use `"input": "full_image"` (§3.1);
   evidence entries use `input: full | crop:<name>` (§4.1). Both are kept as `str`; no
   canonical form chosen.
2. **Call-cap access for conditions** — resolved: `evaluate` takes the graph `Budget` as
   the keyword-only argument `budget`.
3. **B8 linter inputs** — open. The "8-token n-gram overlap with DEV reports" rule (§7.4)
   needs DEV report text, which `validate()` does not receive and this repo may not access.
4. **Limitation-sentence provenance** — resolved: `ReportSentence.region`, required iff
   `kind == limitation`.
5. **`run` vs `arm`** — resolved: model validators on `State` and `StudyInput` require
   `run` exactly for arm F.
6. **Bilateral-merged entries (R6)** — resolved: `EvidenceEntry.derived_from`; `call_id`
   optional; exactly one of the two.
7. **ZOOM/PROBE template IDs** — resolved by convention: the template ID is derived from
   the node type and target concept; the nodes carry no template field.

## Alternatives considered
- `Budget.max_calls: int` with an edited fixture — the fixture would no longer be the §3.1
  example verbatim.
- One flat `Node` with optional fields — I3 would become a validator rule instead of a
  schema property, and per-type fields could not be required.
- Enumerating relations and variants in the model — would pick values for open decisions
  (§3.4 B1, §20 #22).

## Consequences
- P0 sets the call cap: replace the placeholders in draft graphs; B5 rejects any left.
- §20 #22 decided: add the variant whitelist to the validator; drop the two `spec§20#22`
  markers.
- §20 #10 decided: implement the predicate set, including the budget predicates over
  `state.budget` and `budget`; drop the two `spec§20#10` markers.
- The relation set fixed: add the B1 whitelist; drop the `spec§3.4 B1` marker.
- The template library (M3) must contain a ZOOM/PROBE template for every node type and
  target concept the grammar allows (E1, E6), under the derived IDs.
- Open items 1 and 3 need their own decisions before the modules that use them are built.

## Amendments

### 2026-10-19 — Condition-language markers (decision 0006)
The two `spec§20#10` rows for `conditions/language.py` in the marker table above are
superseded by decision 0006:
- the `parse` marker moved to `conditions/_grammar.py`, which now holds the draft predicate
  set as four markers (`ENTRY_FIELDS`, `QUANTIFIERS`, `STATE_FUNCTIONS`, operators);
- the `evaluate` marker stays in `conditions/language.py`, now reading: the budget predicate
  is `calls_remaining()` only (cap from the graph `Budget`, usage from `state.budget`).

The consequence "§20 #10 decided: … drop the two `spec§20#10` markers" therefore means the
five markers listed in 0006. Open item 2 stays resolved; 0006 also fixes what happens when
the call cap is still a placeholder (`budget_unresolved`).

### 2026-10-29 — Final-check whitelist without F3
The validator's final-check whitelist is F1, F2, F4 (Spec v0.7 §3.4 I4, §5.5; V7-5).
`FinalCheckNode.variant` stays a free string; decision 0009 (amendment 2026-10-29) holds
the rule.

### 2026-11-17 — SECOND_READ target concepts (decision 0019)
`SecondReadNode` gains `concepts: list[str]`, default empty, so files without it still load;
the schema stays `1.1` (an item for spec v0.8). The validator (B9) refuses a SECOND_READ with no
targets. The canonical form now writes `concepts` on every SECOND_READ, so a graph with one that
was hashed before this change hashes differently now; the only such graph was the seed, rebuilt.
