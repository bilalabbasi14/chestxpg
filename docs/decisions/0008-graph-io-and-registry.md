# 0008 — Graph files, canonical hash and registry

- **Date:** 2026-10-19
- **Status:** draft
- **Spec:** §3.1, §3.4 B1/B9, §6 steps 1–2, §7.1, §7.6, §12.3, §12.4; decisions 0002, 0003

## Context
§6 step 1 asks to freeze a graph, record its SHA-256 and commit it to the registry, then
verify the graph's vocabulary hash. §12.3 and §12.4 put the registry under git and pin it.
§7.1 produces child graphs; §7.6 keeps rejected edit sets out of the registry. The spec
fixes neither the file format, what the hash covers, the registry layout, nor where the
vocabulary hash lives: §3.1's `vocabulary_version` is free text
("vocab-1.0.0 (frozen; sha256 recorded)"), and B9 needs the hash itself.

## Decision
**Interface** (`chestxpg.graph`; every Phase 0 signature kept, additions only):
- `load_graph(path)`, `save_graph(graph, path)`, and new `canonical_json(graph) -> bytes`,
  `graph_sha256(graph) -> str`, `check_graph_id(graph_id)`.
- `GraphRegistry(root)` with Phase 0 `get`, `add`, `ids`. New: `register` (returns the
  `RegistryEntry`), `entry`, `verify`, `lineage`, `freeze`. Also new: `GraphStatus`,
  `RegistryEntry`, `DEFAULT_REGISTRY_DIR = Path("graphs")`.
- Errors: `GraphError(ValueError)` with `code`/`message`, subclassed by `GraphFileError`
  and `RegistryError`.
- **New model field** `Graph.vocabulary_sha256: str | None = None` (64 lowercase hex),
  marked `# DRAFT(spec§3.4 B9)`. It is optional, so the §3.1 fixture file (unchanged; its
  spec-match integrity test still passes) parses and round-trips to an equal `Graph`.

**Loading.** Strict JSON: UTF-8 without BOM, duplicate keys rejected at any depth (`json`
would keep the last), no `NaN`/`Infinity`. The schema version is checked before full
validation. Codes:

| Code | Cause |
|---|---|
| `encoding` | not UTF-8, or a BOM |
| `json_invalid` | malformed JSON |
| `duplicate_key` | a key repeated in one object |
| `schema_version_unsupported` | `schema_version` other than `"1.1"` |
| `unknown_field` | a field the model does not know, at any depth |
| `schema_invalid` | any other model error, or a non-object top level |
| `graph_id_unsafe` | `graph_id` or `parent_id` fails the ID rule below |

**Canonical form.** `json.dumps(graph.model_dump(mode="json"), sort_keys=True, indent=2,
separators=(",", ": "), ensure_ascii=False) + "\n"`, encoded as UTF-8; LF only.
- **Kept:** list order (node order is meaningful: region order is evolvable, E4) and nulls
  (no `exclude_none`: `parent_id: null` and `condition: null` carry meaning; the §3.1
  graph gains `"vocabulary_sha256": null`).
- **Readable:** indentation and non-ASCII text are kept for git diffs and the §7.4
  edge-text audit.
- `save_graph` writes it atomically (temp file in the same directory, `fsync`, `os.replace`).
  On failure the temp file is removed and the previous file stays intact (tested by forcing
  `os.replace` and `os.fsync` to fail).

**Graph hash = SHA-256 of the canonical serialisation, not of raw file bytes.**
- Graphs are generated (evolution builds child graphs as model objects), so the hash must
  identify the graph, not one file's formatting. Inputs that differ only in key order or
  whitespace get the same hash (tested).
- The vocabulary is different: it is a hand-written spec file frozen as bytes and listed in
  `docs/spec/SHA256SUMS`, so its hash is over raw bytes (decision 0003).
- In the registry the two coincide: files are stored canonically, so `verify` hashes the
  raw file and compares it with the index. Any edit, even whitespace or line endings, is
  detected.
- **Adding, removing or renaming a `Graph` field changes every graph's canonical hash.**
  Future schema changes therefore need a decision record, which states how registered
  graphs are re-registered.

**Graph IDs** become file names. `^[a-z0-9]+(?:[.-][a-z0-9]+)*$`, at most 64 characters:
- **Excluded:** path separators, `..`, a leading or trailing dot, spaces and underscores.
- **Lowercase only:** Windows file names ignore case.
- **No Windows device names**, even with an extension (`con`, `nul`, `com1`, `lpt9.v2`, …).

The ID is checked by load, save and every registry method.

**Registry layout** (`root`, required):
- **`<graph_id>.json`:** one canonical file per graph.
- **`_index.json`:** `{"registry_format": 1, "graphs": [...]}`.
  - Columns: `graph_id`, `parent_id`, `sha256`, `vocabulary_version`, `vocabulary_sha256`,
    `status`.
  - Sorted by `graph_id`, in the same canonical encoding, so the bytes do not depend on
    registration order (tested).
  - The leading `_` cannot start an ID, so no graph file can collide with it.
- **No cache:** the index is re-read on every call.
- **One writer** at a time is assumed.
- **No git:** the registry never runs git; committing stays manual.

**Registry operations.**

| Operation | Behaviour |
|---|---|
| `register(graph)` | stores a `draft`; identical content again is a no-op (after `verify`) |
| — refusals | other content under the ID → `graph_id_conflict`; unregistered (or self) parent → `parent_missing`; tampered stored file → `hash_mismatch` |
| — crash recovery | a graph file left without an index row is adopted only if byte-identical, else `graph_id_conflict` |
| `get(id)` | `verify` first; a mismatch raises `hash_mismatch`, so a tampered graph is never returned |
| `verify(id)` | file exists, raw bytes hash to the index `sha256`, and the graph inside has this ID (catches swapped files) |
| `lineage(id)` | `[id, parent, …, seed]`; a loop in a tampered index → `lineage_cycle` |
| `entry(id)`, `ids()` | index row; sorted IDs; unknown ID → `not_registered` |

**Status values** `draft` | `frozen`, marked `# DRAFT(spec§6)`. Status lives only in the
index, so freezing never changes a graph's hash or file (tested). There is no `rejected`
status: rejected edit sets never enter the registry (§7.6).

**`freeze(graph_id)`** (§6 step 1):
- verifies the file hash first (`hash_mismatch`);
- refuses a graph without `vocabulary_sha256` (`vocabulary_hash_missing`);
- refuses a budget that still holds a placeholder such as `"<set from P0>"`
  (`budget_unresolved`), since a frozen graph must be runnable;
- is irreversible, and freezing a frozen graph is a no-op;
- **does not run the validator.** `graph` cannot import `validation`, because
  `validation` imports `graph`. The caller must run `validate()` and get a clean result
  before freezing; the docstring says so.

**Draft IDs while the vocabulary is unfrozen** (option a): enforced on status, not on
names. `freeze` needs a recorded vocabulary hash. The naming convention (`seed-v0-draft`
until M2b, never `seed-v1`) is checked in review.

**DRAFT markers introduced:**
- `# DRAFT(spec§3.4 B9)` on `Graph.vocabulary_sha256` (`graph/models.py`);
- `# DRAFT(spec§6)` on `GraphStatus` (`graph/registry.py`).

## Alternatives considered
- **Hash the raw file bytes** — the same graph would get different hashes from
  differently formatted files, and an evolved graph built in memory would have no hash
  until written.
- **Compact canonical form** (no indent) — equally deterministic, but one-line diffs make
  the edge-text review hard.
- **`exclude_none`** — would drop `parent_id: null` and `condition: null`, which carry
  meaning.
- **Vocabulary hash parsed out of `vocabulary_version`, or `vocabulary_version` redefined
  as the hash** — the first is fragile; the second changes what the §3.1 field means.
- **A `graph_id` pattern on the model** — would reject graphs at construction, a
  non-additive change; the rule sits where IDs become file names.
- **`GraphRegistry(root=Path("graphs"))` as a default** — a relative default writes into
  whatever the working directory is; tests could touch the real registry.
- **A `-draft` suffix rule** (option b), **or no check** (option c) — rejected in favour
  of the status rule (a).

## Consequences
- **Validator (module 4):**
  - B9 compares `vocabulary_sha256` with the frozen vocabulary file's hash and should
    require it for any graph to be frozen.
  - B1's "valid JSON" part is covered by `load_graph`.
  - The freeze workflow is `validate()` clean, then `freeze()`.
- **P0:** set the integer call cap and reserve before any graph can be frozen.
- **M2b (vocabulary frozen):** record `vocabulary_sha256` in the seed graph, register the
  seed under its final ID, freeze it, and commit `graphs/`.
- **Evolution (§7.1):** register each accepted incumbent with `parent_id` = the previous
  incumbent; lineage then runs back to the seed. Rejected candidates are never registered.
- **Schema changes:** any change to `Graph`'s fields changes every canonical hash; record
  it in a decision record and re-register.
- **Concurrency:** if parallel runs ever register graphs, add a lock file; the registry
  assumes a single writer.
