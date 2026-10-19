# 0006 — Condition language: grammar, draft predicate set, parser

- **Date:** 2026-10-19
- **Status:** draft
- **Spec:** §3.1 (example condition), §3.3, §3.4 B6/B9, §4.1, §4.3, §7.3 E2; §20 #10

## Context
§3.3 asks for predicates over the state in a restricted expression language: comparisons,
`any/all/count` over evidence entries, region status and budget checks, with concept
literals from the vocabulary and no LLM in the loop. The predicate set is open until
pre-registration (§20 #10). The spec fixes neither the grammar nor the parser, nor what
happens with unknown literals, a missing region or an unresolved call cap.

## Decision
**Interface** (`chestxpg.conditions`; Phase 0 signatures unchanged, additions only):
- `parse(text, vocabulary) -> Condition` and `evaluate(condition, state, *, budget) -> bool`.
- `Condition` keeps `source` (the text, unchanged) and gains a private checked tree that
  only `parse` sets. A `Condition(source=...)` built directly raises `not_parsed` in
  `evaluate`.
- `ConditionError(ValueError)` with `code`, `message` and `col` (1-based column, when known).

**Parser approach: Python's `ast` with a whitelist and an own interpreter.**
`ast.parse(text, mode="eval")` only builds Python's syntax tree. It calls
`compile(..., PyCF_ONLY_AST)` inside the standard library, which returns a tree and
executes nothing. `_parser.py` walks that tree, rejects every node type it does not handle,
and converts the rest into the module's own frozen dataclasses (`_nodes.py`).
`_interpreter.py` evaluates only those. There is no `eval`, `exec`, `compile` or
`__import__` in the package, and the interpreter reads entry fields through an explicit
table, not `getattr`.
- Chosen over a hand-written parser because the §3.1 example is Python expression syntax
  and parses verbatim (tested against the real vocabulary). It is also less code to get
  right, and gives column positions.
- Cost: the accepted surface syntax is that of Python 3.11's `ast` (the project pins 3.11).
- Input limits, checked before conversion: at most 1,000 characters and nesting depth 32.
  `SyntaxError`, `ValueError` (e.g. null bytes), `RecursionError` and `MemoryError` from
  `ast.parse` become `syntax`.

**Grammar** (informal; `<lit>` is a quoted string or a non-negative integer):
```
condition := condition and condition | condition or condition | not condition
           | ( condition ) | any(pred) | all(pred) | operand op lit | operand in [lit, ...]
pred      := a condition that may use e.<field>; quantifiers cannot be nested
operand   := e.<field> | count(pred) | region_status('<region>') | calls_remaining()
op        := == | != | < | <= | > | >=
```
- Field or function on the left, literal(s) on the right; one comparison per expression
  (no `a < b < c`); `in` takes a non-empty list literal (not a tuple).
- `e` exists only inside `any/all/count` and only as `e.<field>`.
- Not in the language: `not in`, `is`, arithmetic, unary minus (so no negative literals),
  `True`/`False` as values, floats, calls other than the five functions, keyword or starred
  arguments, attribute access other than `e.<field>`, subscripts, lambdas, comprehensions,
  conditional expressions, f-strings, walrus assignments, dict/set literals.

**Draft predicate set** (all in `_grammar.py`):

| Construct | Type | Operators | Literal check at parse time |
|---|---|---|---|
| `any(P)`, `all(P)` | bool | — | — |
| `count(P)` | int | all six, `in` | non-negative integer |
| `e.concept` | concept | `==` `!=` `in` | active concept or OTHER (B9); OTHER found by status `other` |
| `e.assertion` | enum | `==` `!=` `in` | `Assertion` value |
| `e.side` | enum | `==` `!=` `in` | `Side` value |
| `e.zone` | enum | `==` `!=` `in` | `Zone` value |
| `e.region` | region | `==` `!=` `in` | vocabulary region |
| `e.severity` | string | `==` `!=` `in` | any string (no scale approved, D13) |
| `e.source_node` | string | `==` `!=` `in` | any string; node IDs are the validator's (B6) |
| `e.agreeing_support` | int | all six, `in` | non-negative integer; = support records with `agrees` true |
| `region_status('<r>')` | enum | `==` `!=` `in` | `<r>` a vocabulary region; value a `RegionStatus` |
| `calls_remaining()` | int | all six, `in` | non-negative integer |

**Error codes.**
- Parse time: `syntax`, `too_long`, `too_deep`, `unknown_function`, `unknown_field`,
  `unknown_name`, `unknown_operator`, `e_outside_quantifier`, `nested_quantifier`,
  `bad_arguments`, `concept_not_active`, `region_unknown`, `enum_value_invalid`,
  `type_error`.
- Evaluate time: `not_parsed`, `region_not_in_state`, `budget_unresolved`.

**Evaluation.**
- `any` over empty evidence is false, `all` is true, `count` is 0.
- `and`/`or` short-circuit left to right as written.
- `region_status` of a region absent from `state.regions` raises `region_not_in_state`. It
  is never guessed (e.g. as `pending`).
- `calls_remaining() = budget.max_calls − state.budget.calls_used`. A placeholder cap
  (`"<set from P0>"`, decision 0003) raises `budget_unresolved`. A condition that does not
  read the budget evaluates normally under a placeholder.
- Pure: `state` and `budget` are only read; same inputs give the same result (tested).

**Questions settled for this draft.**
- Support form: `e.agreeing_support` (count of agreeing records), not the raw list or a
  per-source function.
- Budget: `calls_remaining()` only. The reserve for invariant-guaranteed steps (§5.2
  `budget_floor`) belongs to executor admissibility.
- Missing region: raise.
- `not in`: left out; `not (x in [...])` expresses it.

**DRAFT markers** (all `spec§20#10`):

| Location | Assumption |
|---|---|
| `conditions/_grammar.py` `ENTRY_FIELDS` | readable entry fields, incl. `agreeing_support` |
| `conditions/_grammar.py` `QUANTIFIERS` | `any`, `all`, `count` over evidence with `e`; no nesting |
| `conditions/_grammar.py` `STATE_FUNCTIONS` | `region_status('<region>')`, `calls_remaining()` |
| `conditions/_grammar.py` operators | equality and `in` for all kinds, ordering for integers only |
| `conditions/language.py` `evaluate` | budget predicate is `calls_remaining()` only |

These replace the two `spec§20#10` rows for `conditions/language.py` in decision 0003's
marker table. The `parse` marker moved to `_grammar.py`, where the predicate set now lives.

## Alternatives considered
- Hand-written tokenizer and parser — full control of the grammar, but about three times
  the code, with precedence and error handling to get right by hand. The §3.1 syntax is
  already Python's.
- `ast` plus `eval` on the whitelisted tree, or `ast.literal_eval` — any `eval`-based path
  makes the security argument depend on the whitelist alone, so it is ruled out.
- `e.support_count` (all records) or `has_support(e, '<source>')` — the first ignores
  `agrees`; the second adds a function and a source enum before any condition needs it.
- `region_status` of a missing region as `pending` — would guess a status (cf. R7's spirit).
- `optional_calls_remaining()` (cap − reserve − used) — duplicates the executor's budget
  floor.

## Consequences
- **Pre-registration (§20 #10):** freeze `_grammar.py`, drop the five markers and set this
  record to final. E2 then allows edits only between pre-registered predicates.
- **Validator (module 4):** B6 calls `parse` for every edge condition and reports
  `ConditionError.code`. Checking `e.source_node` literals against the graph's node IDs is
  the validator's job.
- **Executor (decision 0007):** `evaluate` needs every coverage region in `state.regions`
  and an integer call cap once P0 sets it. Catch `ConditionError` from `evaluate` as a
  system failure (§5.2), not as `false`.
- **Not checked yet:** per-concept attribute combinations (e.g. `e.side` for a concept
  without side). Add them only if a pre-registered predicate needs it.
- **Tests:**
  - `tests/unit/conditions/`: parse checks, evaluation, security.
  - `tests/integration/test_spec_condition.py`: the §3.1 condition verbatim against the
    real vocabulary.
  - The B9 concept check and the no-eval tests are `integrity`.
