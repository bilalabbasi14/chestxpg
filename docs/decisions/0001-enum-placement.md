# 0001 — Spec enums live in code; vocabulary content stays in the vocabulary

- **Date:** 2026-10-19
- **Status:** draft
- **Spec:** §4.1, §4.2, §4.5, §5.2, §8.4, §9.1; vocab `enums`, `hard_rules` R2

## Context
The project code rules forbid hard-coding concept IDs, region names, labels, thresholds or
lexicon text in `src/`. The models still need typed values for fields whose allowed values
the spec fixes as schema (assertion states, side, zone, statuses), and R2 must be enforced
by the evidence model itself, which needs the `OTHER` concept ID.

## Decision
**Spec-defined enumerations are Python `StrEnum`s in `src/chestxpg/enums.py`:**

| Enum | Source | Checked against vocab |
|---|---|---|
| `Assertion` | §4.1, §4.5 | yes (`enums.assertion`) |
| `Side` | §4.1 | yes (`enums.side`) |
| `Zone` | §4.1 | yes (`enums.zone`) |
| `RegionStatus` | §4.1 | yes (`enums.region_status`) |
| `ConceptStatus` | §4.5 | yes (`enums.concept_status`) |
| `ConceptKind` | vocab | yes (`enums.concept_kind`) |
| `Split` | §8.4, §7.1 (PILOT, TEST, CONFIRM, POOL, DEV, VAL) | no (not in vocab) |
| `Arm` | §9.1 (A, B, D, F) | no |
| `Outcome` | §4.2 | no |
| `FailureCode` | §5.2 "Logged as" | no |

- Enums mirrored from the vocabulary keep its member order. The integrity test
  `tests/integration/test_vocab_enums.py` fails if code and vocabulary diverge.
- The evolution run number of arm F is a separate field (`State.run`, `StudyInput.run`),
  not part of `Arm` (F₁–F₃ are runs of one arm).
- `n/a` is spelled `Side.NA` / `Zone.NA` in code.
- `concept_query_status` and `report_state` are not mirrored yet: no Phase 0 model uses
  them. Add them, and extend the integrity test, when a module does.

**Small enums local to one model stay in that module:** `SupportSource`,
`ConflictStatus`, `SentenceKind`, `StudyNormal` (`state/models.py`), `NodeType`
(`graph/models.py`), `TextLLMRole` (`backends/types.py`), `CheckId`
(`validation/validator.py`).

**Concept IDs and region names are plain `str`,** checked at runtime against the loaded
vocabulary (by the validator, conditions and executor), never enumerated in code.

**`OTHER_CONCEPT_ID = "OTHER"`** (`state/models.py`) is the single vocabulary literal in
`src/`. It is treated as schema: §4.1 writes the concept field as
`<active concept ID> | OTHER`. An integrity test checks that the vocabulary has a concept
with this ID, `status: other`, and no `absent` in its allowed assertions. The model enforces:
- R2: an `OTHER` entry with assertion `absent` is rejected;
- `other_text` is required for `OTHER` and rejected for any other concept.

The `OTHER` token limit (`constraints.max_tokens`) stays in the vocabulary and is a runtime
check, not a model constraint.

`study_normal` is the enum `StudyNormal {true, false, undetermined}`, `None` until computed.

## Alternatives considered
- Enums generated from the vocabulary at import time — the schema would change silently
  when the draft vocabulary changes, and mypy could not check uses.
- Concept IDs as an enum — hard-codes vocabulary content and would need a code change for every
  vocabulary revision.
- `OTHER` read from the vocabulary at runtime — R2 could then not be enforced by the model
  alone, and a vocabulary missing `OTHER` would silently disable it.
- `study_normal: bool | Literal["undetermined"]` — workable; an enum was preferred for a
  single string type in logs.

## Consequences
- Changing a mirrored enum in the vocabulary fails the integrity test until `enums.py` is
  updated in the same change.
- When the vocabulary is frozen (M2b), re-run the integrity tests against `vocab-1.0.0`.
- Requiring `other_text` for `OTHER` goes beyond §4.1's wording ("only if concept == OTHER").
  **Accepted (2026-10-19):** an `OTHER` entry without text carries no finding, so the rule
  stays as implemented in `state/models.py` and its test.

## Amendments

### 2026-10-19 — `concept_query_status` mirrored
`ConceptQueryStatus` is now mirrored in `chestxpg.enums` and checked by
`tests/integration/test_vocab_enums.py` and the loader's `enum_mismatch` check (decision
0005). The note above that it is not mirrored yet no longer applies; `report_state` is
still not mirrored.

### 2026-10-19 — `FailureCode` gains two FINAL_CHECK codes
`FailureCode` mirrored only the §5.2 "Logged as" column. Two codes are added for
FINAL_CHECK (decision 0010):
- `unsupported_negative`: §5.5 "remove the sentence (code); log `unsupported_negative`" (R3);
- `contradiction_unresolved`: an LLM contradiction flag that a regeneration cannot clear,
  because the regenerated report is identical to the previous one. The report is kept, and
  this is logged instead of `forced_template`, so LLM false positives do not inflate the
  forced-template rate.

`tests/unit/executor/test_contract.py` lists the full set.

### 2026-11-13 — `final_check_failed`; `contradiction_unresolved` reworded (spec v0.7.3 W-1)
- **`final_check_failed`** replaces `template_check_failed`: a kept report fails a code check
  (decision 0010 amendment 2026-11-13). A log's `template_check_failed` reads as it.
- **`contradiction_unresolved`** is now the final check's advisory LLM flag. No regeneration
  exists to clear it, and it never changes the report.
