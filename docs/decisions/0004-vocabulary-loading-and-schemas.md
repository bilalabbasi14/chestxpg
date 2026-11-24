# 0004 — Vocabulary loading, validation and schema generation

- **Date:** 2026-10-19
- **Status:** draft
- **Spec:** §3.2, §3.4 B9, §4.1, §4.5, §7.2, §12.3 "Vocabulary tooling", §12.4; vocab `hard_rules`; D3, D12, D13

## Context
§12.3 asks for a loader that validates the vocabulary, generates per-region question sets
and JSON schemas, and computes the vocabulary hash. The spec does not fix the shape of the
`region_findings_v2` output, how merged regions and side crops combine question sets and
schemas, where `absent` may appear in a VLM answer, or the full list of validation checks.
The Phase 0 interface (decision 0002) could not express the merged-region union, the
side-crop variant or the inverse map, so additive methods were needed.

## Decision
**Additive interface** (`chestxpg.vocab`; Phase 0 signatures unchanged):
- `Vocabulary.merged_question_set(covers) -> MergedQuestionSet(regions, finding_concepts, yes_no_concepts)`.
- `Vocabulary.region_output_schema(covers, *, crop_side: Side | None = None)`.
- `Vocabulary.inverse_map(evaluator) -> dict[str, list[str]]` (a copy of the file's table).
- `VocabularyError(ValueError)` with `problems: tuple[VocabularyProblem(code, message), ...]`.
  `Vocabulary.__init__` validates, so every instance is valid; all problems are collected
  before raising (structure first: content checks run only on a well-formed file).
- `concept()` and `question_set()` raise `KeyError` for unknown IDs; lists keep file order.

**Question sets (D12).** Findings list = the region's `asks` + `OTHER`; yes/no questions =
asked concepts with `pertinent_negative.value` true. The **merged** set (§3.2 union) is
de-duplicated by concept, ordered by `covers` then `asks`, `OTHER` last. Empty or repeated
`covers` is a `ValueError`.

**Output schema** `region_findings_v2:<covers>` (JSON Schema 2020-12), marked
`# DRAFT(spec§3.2): region_findings_v2 shape undefined; revisit when templates are written on PILOT`
in `vocab/_generate.py`:
```
{findings: [anyOf per (covered region, asked concept) | OTHER per covered region],
 yes_no:   [anyOf per (covered region, asked pertinent-negative concept)]}
```
- Findings item: `region` (const), `concept` (const), `assertion` = the concept's
  `assertions` **minus `absent`**, `side` = concept sides ∩ the region's `sides_allowed`
  (`{n/a}` if side is not applicable), `zone` = concept zone values (`n/a` only if zone is
  not applicable), `severity` = `"n/a"` only (D13: no scale approved). All fields required;
  no extra fields anywhere.
- **`absent` comes only from the yes/no block** (§4.5, D3, D12): the answer is one of the
  concept's `assertions`, so `absent` exists only for an explicitly asked pertinent-negative
  concept. Answers need not be complete: an unanswered question yields no entry, not a
  parse failure.
- Merged regions use per-(region, concept) branches, so `side` follows the item's region.
  A merged lung node reports bilateral edema as two entries (right, left), which RECORD
  merges under R6 — the intended behaviour.
- **Side-crop variant:** `side` is restricted to `{crop_side}`. `crop_side` must be
  `right` or `left` (crops are named by patient side, §3.2) and allowed in every covered
  region; a crop that leaves an asked concept without a side is rejected (`ValueError`).
- `OTHER`: `region` (always required: one branch per region, so the file's
  `region_required` is not read), `other_text` (non-empty string; the 8-token limit stays a
  runtime check, decision 0001), `assertion` from `constraints.assertions` minus `absent`
  (R2, enforced even if the file were wrong), optional `side` within the region's sides —
  optional because the file's `constraints.side_optional` says so (read, not assumed). No
  zone or severity.

**OTHER found by status.** The loader identifies `OTHER` as the single concept with
`status: other`, not by ID: decision 0002 lets `vocab` import only `enums`, so it cannot
import `OTHER_CONCEPT_ID` from `state`. The integrity test
`tests/integration/test_vocab_enums.py` ties that ID to the status.

**Hard rules.** The vocabulary IDs R1–R7 are canonical in code. The check requires exactly
one rule per prefix `R1_` … `R7_` (`HARD_RULE_PREFIXES`, `vocab/_checks.py`). The prefixes
are treated as schema, like `OTHER_CONCEPT_ID`. Their numbering differs from the numbered
list in spec §4.5 (§4.5: 3 = writer negatives, 4 = No Finding / `study_normal`, 5 =
bilateral merge, 6 = owner region; vocab: R3 = negative provenance, R4 = verifier no
additions, R5 = no "no finding", R6 = bilateral merge, R7 = side never guessed). Code,
tests and logs cite the vocabulary IDs.

**Label evaluator literal.** `LABEL_EVALUATOR = "chexbert"` (`vocab/_checks.py`) names the
evaluator mapping whose `all_labels`, `gate_labels` and `inverse_map` the concepts'
`chexpert_label` field refers to. It is a file key, not a label.

**Validation checks** (problem codes). Requested: `duplicate_concept_id`,
`owner_region_unknown`, `asks_not_active`, `chexpert_label_unknown`,
`gate_labels_not_subset`, `inverse_map_inconsistent`, `other_missing`,
`other_allows_absent`, `limitation_sentence_missing`, `hard_rules_missing`,
`enum_mismatch`. Added (approved in the plan): `duplicate_key` (YAML duplicate mapping
keys, which `safe_load` would silently drop), `pertinent_negative_missing` (no silent
`false` default), `asks_duplicate`, `secondary_region_unknown`, `value_not_in_enum`,
`side_intersection_empty`. Added during implementation: `yaml_invalid`,
`structure_invalid`, `active_field_missing` (an active concept without `assertions`,
`side` or `zone`, or an applicable side/zone without values), `assertions_absent_only`
(an active concept whose findings entry would have no assertion), `hard_rules_duplicate`,
`other_duplicate`, `other_constraints_missing`; `hash_unavailable` for `sha256` on a
vocabulary built without file bytes. `value_not_in_enum` checks against the code enums
(`chestxpg.enums`), not the file's own `enums`, so a file-enum mismatch is reported once
as `enum_mismatch`. Each check has a fixture in `tests/fixtures/vocab/` or a mutation test
in `tests/unit/vocab/test_load_validate.py`; each invalid fixture breaks exactly one check.

**Hash and line endings.** `Vocabulary.sha256` hashes the raw file bytes (decision 0003).
`.gitattributes` (`* text=auto eol=lf`, `docs/spec/** -text`, `tests/fixtures/** -text`)
keeps checked-out bytes identical on every platform; without it, a Windows checkout with
`core.autocrlf=true` had CRLF endings and a different hash. An integrity test pins the spec
vocabulary's hash to its entry in `docs/spec/SHA256SUMS`.

**Note for the executor (out of scope here).** A findings-list `present_*` entry and a
yes/no `absent` answer for the same concept in the same call is a conflict for the
verifier (§5.4), not two independent entries.

## Alternatives considered
- Concept-level schema union (one branch per concept across `covers`) — `side` could not
  depend on the region, so a right-lung item could claim `left`.
- `absent` allowed in the findings list for every concept, or for pertinent negatives
  only — `absent` would no longer require an explicit question (§4.5, D3).
- Requiring an answer to every yes/no question — a single missing answer would make the
  whole call a parse failure (§5.2) and mark the region `not_assessed`.
- Side crop as a separate method — the keyword argument keeps one schema entry point and
  existing calls unchanged.
- `OTHER` identified by `OTHER_CONCEPT_ID` — would make `vocab` import `state`.
- Value checks against the file's enums — one enum edit would be reported twice.

## Consequences
- Templates (M3, PILOT): fix the `region_findings_v2` shape and drop the `spec§3.2`
  marker in `vocab/_generate.py`, or record the change here.
- The executor parses VLM output with these schemas, creates `absent` entries only from
  yes/no answers, and hands findings/yes-no conflicts to the verifier.
- Validator B7/B9 and E10/E12 use `region_output_schema(covers, crop_side=...)` and
  `active_concept_ids()`; graph `input` names still need a mapping to `crop_side`
  (decision 0003 open item 1).
- When the vocabulary is frozen (M2b), re-run the integrity tests; the hash pin follows
  `docs/spec/SHA256SUMS`.
- A severity scale approved under D13 changes the `severity` enum and its tests.

## Amendments

### 2026-10-19 — `n/a` side and zone in VLM output
**Problem.** Findings items required a zone from the concept's list and a side from
concept sides ∩ region sides. Several lists have no `n/a`: the zone lists of LUNG_OPACITY,
CONSOLIDATION, ATELECTASIS, EDEMA and LUNG_LESION; the side of PLEURAL_EFFUSION and
PNEUMOTHORAX in pleura; the side of FRACTURE and SUPPORT_DEVICE (whose lists drop the
regions' `n/a`). The VLM therefore had to name a location it may not see. That fabricates
detail that GREEN category (c) counts as a location error, and goes against the spirit of
R7 (`side_never_guessed`; its text covers verifier conflicts, which already resolve to
`n/a`).

**Decision.** `n/a` ("not specified") is added to VLM output, beyond the per-concept lists:
- **zone:** wherever zone applies;
- **side:** only when more than one side is left after concept ∩ region (∩ crop). Where
  the region or the side crop fixes the side (lungs, side-crop variants, heart), the side
  stays fixed.

Implemented in `vocab/_generate.py` (`_with_unspecified`) as an override marked
`# DRAFT(spec§4.1): n/a side/zone in VLM output until vocab v0.2 …` (the agreed marker
form). The vocabulary lists are not changed (`docs/spec/` is read-only).
Agreed with the reviewer (Bilal), 2026-10-19.

**Consequences.**
- **Vocab v0.2:** add `n/a` to the side and zone lists where they apply, then remove the
  override and its marker; the schema stays the same.
- **Downstream:** the lexicon already omits `n/a` zones and writes `{side_adj}` as "" for
  `n/a`; `merge_bilateral` pairs only right with left, so `n/a` entries are never merged.
  The zone exception for merged entries in decision 0005 (S3) is no longer an exception.
- **Tracing (later):** log the `n/a` side and zone rate per concept, so that the VLM
  overusing `n/a` instead of a visible side shows up.

### 2026-10-19 — Notes for the executor (7b), not implemented here
- **Strict schema vs §5.2.** `region_output_schema` rejects any concept a region does not
  ask. Used for **constrained decoding** that is intended: the VLM cannot produce an
  out-of-set concept. Used to **validate unconstrained output** whole, one stray concept
  would fail the call as `parse_fail` and, after the retry, make the region
  `not_assessed`. The executor must parse with a lenient envelope, check items one by one,
  and apply §5.2 per item (synonym lookup → `OTHER` if it passes the linter → drop and log
  `concept_unmapped`) before `record_region_answer`. Out-of-list attribute values (e.g. a
  zone "posterior") are dropped or set to `n/a` and flagged, never mapped to a listed value.

### 2026-10-19 — `Vocabulary.allowed_sides` (review of PR #4)
Additive accessor `Vocabulary.allowed_sides(region, concept, *, crop_side=None) -> list[str]`:
exactly the `side` enum of the output schema for that (region, concept), including the
`n/a` override; for `OTHER`, whose side is optional, the region's sides plus `n/a`. The
schema and the accessor share one function (`concept_side_enum`), and a test checks that
they agree for every region, concept and crop of the fixture and of `vocab_v0.1.yaml`.
`state.rules` uses it to check recorded sides and to decide which entries may be merged
(decision 0005, "Review of PR #4").

The `region_findings_v2` schema is **unchanged** by `yes_no_side` (decision 0005): yes/no
items are still `{region, concept, answer}` with no side, and the VLM is asked the same
question. `yes_no_side` only sets the side stored on the evidence entry built from a
yes/no answer, which records the scope of the question.

### 2026-10-29 — Optional `blockable_terms` and `negation_cues`
**Problem** (Spec v0.7 §4.5 "OTHER mechanism"; V7-9; v0.7.1 §4 B2.8). The new OTHER
runtime checks need two lists the v0.1 file does not have: terms of the excluded and
derived concepts (PNEUMONIA and NO_FINDING have no display name or synonym, so the linter
had nothing to block) and the negation cues. The real lists arrive with vocabulary v0.2.

**Decision** (`vocab/_file.py`, `vocab/vocabulary.py`):
- **`blockable_terms`** (list of strings, per concept) → `Concept.blockable_terms`;
  **`negation_cues`** (list of strings, top level) → `Vocabulary.negation_cues()`. Both
  keep file order and return copies.
- **Both are optional; absent means an empty list**, so `vocab_v0.1.yaml` loads unchanged
  and its hash is unaffected. A value that is not a list of strings is `structure_invalid`.
- The loader does not restrict which concept statuses may list `blockable_terms`; the
  OTHER check reads them for excluded and derived concepts only (decision 0010 amendment
  2026-10-29). The B8 edge-text linter is unchanged and does not read them.

**Tests:** `tests/unit/vocab/test_other_checks.py` (both fields read from the fixture
vocabulary; absent fields are empty; not-a-list is a structure problem; vocabulary v0.1
has none, integrity). The fixture vocabulary `validator.yaml` now defines both, so the
fixture graphs record its new hash.

### 2026-10-29 — The B8 linter reads `blockable_terms` too
Correction to the amendment above: the B8 edge-text linter now also blocks the blockable
terms of excluded and derived concepts (decision 0009 amendment 2026-10-29; Spec v0.7
§7.4; v0.7.2 V72-3). The loader is unchanged.

### 2026-10-29 — Vocabulary v0.2 adopted; the `n/a` override removed
**Change** (vocabulary v0.2; spec v0.7 §4.5, V7-1, V7-9). `docs/spec/vocab_v0.2.yaml`
(0.2.0-draft, not frozen) is the real vocabulary: the seed builder, the demo run, the e2e
server, the web API's default and the integrity tests read it. `vocab_v0.1.yaml` stays in
`docs/spec/` unchanged and still loads. The v0.2 header lists every change from v0.1
(C1–C9).

**Loader.** No change. `blockable_terms` and `negation_cues` (amendment above) now hold the
real lists: 9 negation cues and 11 blockable terms (PNEUMONIA 3, NO_FINDING 8). The new
keys `lexicon.absent_sided`, `lexicon.second_lexicon` and `metadata.previous_version` are
ignored, as unused keys are; the writer cannot reach `absent_sided` (decision 0010).

**The `n/a` override (amendment 2026-10-19) is removed.** v0.2 lists `n/a` in every
per-concept side list, in every zone list where zone applies, and in the pleura's
`sides_allowed` (C1), so `vocab/_generate.py` takes sides and zones as listed and its two
`DRAFT(spec§4.1)` markers are gone. For v0.2 the generated schemas, `allowed_sides` and
`yes_no_side` are identical to what the override produced, for every region, merge and
side crop of the template manifest: the lungs and side crops still fix their side. The one
difference from v0.1 comes from C1 itself: the OTHER branch in the pleura (and in the
merged pleura node) now lists `n/a` as a side. The item parser already recorded an OTHER
`n/a` side as unspecified, so parsing is unchanged. The fixture vocabularies list `n/a`
the same way. The "Tracing (later)" item (an `n/a` rate per concept) stays open.

**Tests:** `tests/integration/test_vocab_v0_2.py` (`n/a` offered exactly where side or
zone is not fixed; the OTHER checks with the real lists); `tests/unit/vocab/
test_output_schema.py` (no `n/a` the vocabulary does not list); `tests/unit/vocab/
test_other_checks.py` (v0.1 still loads, with no terms).

### 2026-11-07 — `Vocabulary.evaluator_mapping`
**Additive** (no existing signature or check changes): `Vocabulary.evaluator_mapping(evaluator)
-> dict[str, Any]` returns the file's `evaluator_mappings.<evaluator>` block as written, as a
deep copy, and raises `KeyError` for an evaluator the file does not list. The evaluation module
reads the tables the loader does not use through it: the assertion rules, the label families,
the strata lists and GREEN's categories (decision 0015).

**Why the block as written, not typed tables.** The loader checks the label evaluator's
`all_labels`, `gate_labels` and `inverse_map`, which the concepts' `chexpert_label` refers to.
The other tables have meaning only for the evaluators: the four label values are the labeler's
output classes. The evaluation module therefore parses and checks them itself, with its own
errors. Loading is unchanged: a file without those tables (v0.1, the fixtures) still loads.

**Tests:** `tests/unit/vocab/test_evaluator_mapping.py`.

### 2026-11-10 — Region text for the prompt templates (decision 0017)
The template renderer names regions and their scope from the vocabulary. `Vocabulary` gains
three accessors:
- `region_display(region)`: the display name, or the ID if the file has none.
- `region_scope(region)`: `scope`, then the `scope_extensions` items, each once.
- `allowed_zones(concept)`: the findings schema's `zone` enum.

The file model reads the regions' `display`, `scope` and `scope_extensions` (all optional). A
file without them still loads, and the schemas and question sets are unchanged.

**Tests:** `tests/unit/vocab/test_region_text.py`.

### 2026-11-20 — Severity is not asked (researcher decision)
**Problem.** A findings item had to carry `"severity": "n/a"`, the only value allowed while D13
approves no scale. On 16 public NIH images, Qwen2.5-VL-7B left the field out of 12 heart-read
findings, and all 12 were dropped for a field that could only be `n/a`.

**Decision:**
- **The schema:** a findings branch of `region_findings_v2:<covers>` has no `severity`; its
  required fields are region, concept, assertion, side and zone. The prompt templates no longer
  ask for it.
- **The entries:** code sets `severity = n/a` on every region-read entry, as zooms and probes
  already did. So the evidence, the condition language's `e.severity` and the merge rule
  ("severity if equal, else `n/a`") are unchanged.
- **A severity the model gives anyway** is ignored. One other than `n/a` is logged
  `attribute_coerced` (decision 0010, amendment 2026-11-20).
- **Out-of-list zones and sides** now take this record's "set to `n/a` and flagged" route
  where `n/a` is listed (decision 0010, amendment 2026-11-20).
- **When D13 approves a scale,** the field returns to the schema with that scale.
- **Departure:** spec v0.7 §2 (the VLM's role) lists "severity `n/a`" in the findings reply.
  It is an item for spec v0.8.

**Tests:**
- `tests/unit/vocab/test_output_schema.py`: no branch asks severity, and a finding without it
  is valid.
- `tests/integration/test_template_library.py`: no prompt asks for a severity, in any template
  set.

### Amendment 2026-11-24: vocabulary v0.3 is the real vocabulary

On PILOT (task 3d round 1, MedGemma-4B), the two largest remaining over-calls were concepts
asked in a findings list. ENLARGED_CARDIOMEDIASTINUM was present in 43 of 50 studies of the
check run, with a reference of 0; FRACTURE in 16, with a reference of 2. Concepts asked as
yes/no questions over-called far less. Researcher decision 2026-11-24 (both researchers,
[CLIN]), recorded as an approved exception to the read-only rule for the spec folder:

- **`docs/spec/vocab_v0.3.yaml`** (`0.3.0-draft`) is v0.2 with three changes, C10–C12 in its
  header:
  - ENLARGED_CARDIOMEDIASTINUM becomes a pertinent negative;
  - FRACTURE becomes a pertinent negative;
  - the airway read no longer asks ENLARGED_CARDIOMEDIASTINUM.

  By D12, each of the two concepts is then asked as a yes/no question (the heart read and the
  bones read), and it may be written as a stateable negative (R3w: "No enlarged
  cardiomediastinal silhouette.", "No fracture."). The airway read lists only OTHER and asks no
  question. Nothing else changes. v0.2 stays unchanged, and `SHA256SUMS` lists both files.
- **Every default path** (the scripts, the web API settings, the test conftest) now names v0.3.
  An earlier run is analysed with `--vocab docs/spec/vocab_v0.2.yaml`.
- **The seed graph** `seed-v0-draft` is rebuilt against v0.3. Only its `vocabulary_version`
  changes (decision 0012, amendment of the same date). The webapp fixtures are regenerated.

**Tests:** `tests/integration/test_vocab_v0_3.py` checks that v0.3 is the real vocabulary, that
both concepts are asked as yes/no questions, that only the heart asks the silhouette, and that
nothing else differs from v0.2. `test_vocab_v0_2.py` now checks v0.2's changes on the real
vocabulary, and that the v0.2 file still loads.

### Amendment 2026-11-24 (M2b): the vocabulary frequency audit

Spec v0.8 §8 "Vocabulary frequency audit (D9)" allows a term count; this is the tool.

- **`scripts/frequency_audit.py`** reads the PILOT and POOL manifests only (every hash checked
  against the key first) and the reports through the data module. Per candidate concept it
  counts the studies whose Findings mention one of its terms as whole words, not negated, and
  those that mention it only negated; a mention is negated when a vocabulary negation cue comes
  earlier in its sentence. Active concepts are counted from the CheXpert labels (positive or
  uncertain) of the same studies. It prints counts and fixed names only.
- **`config/frequency_audit_terms.yaml`** holds the term lists: exactly the vocabulary's
  candidate concepts, lower case. They are draft wording, used only to count.
- **Activation rule (researcher decision 2026-11-24):** the audit activates nothing. A
  candidate mentioned in at least 10% of the studies is marked for the researchers.
- **Limits:** a cue-before-term rule misses negation that comes after the term, and a term
  can name a finding outside the candidate (e.g. "degenerative changes" of the shoulder).

**Tests:** `tests/integration/test_frequency_audit.py`.

### Amendment 2026-11-24 (M2b): a second lexicon and the round trip

Spec v0.8 §4.5 (D14 round trip) and §11.6 item 10 (lexicon swap; V7-11).

- **`load_lexicon(path)`** reads a file holding the single key `lexicon`, in the vocabulary
  lexicon's form, with the same checks. **`Vocabulary.with_lexicon(lexicon)`** gives the same
  vocabulary writing with another lexicon; its hash is unchanged, so a use records the
  lexicon's own hash. Both are additions; nothing existing changes.
- **The sided negative** (`absent_sided`, v0.2 C3) now has its placeholders checked on load, but
  the vocabulary still does not expose it, so the writer cannot use it (R3w; open item V13).
- **`config/lexicon_second.yaml`**: the second lexicon (researcher-approved wording, draft
  until M2b). Its negatives were revised after the first round trip ("{display} is not seen."
  read positive or uncertain), before any freeze, as `on_mismatch` allows.
- **`scripts/lexicon_round_trip.py`** renders every phrase of both lexicons for every active
  concept with the writer's functions (exported from the runners package for this), labels the
  sentences with CheXbert and compares the concept's label with
  `lexicon.round_trip_test.expected`. RadGraph is not yet run (decision 0015, open question 1).
- **Mismatches recorded as limitations (researcher decision):** "Possible cardiomegaly." and
  "Possible enlarged cardiomediastinal silhouette." read positive; the display "opacity" and
  the generic "support device" read blank in several phrases; the second lexicon's "Pulmonary
  nodule or mass is present." reads uncertain.

**Tests:** `tests/unit/vocab/test_lexicon.py`, `tests/integration/test_lexicon_round_trip.py`.

### Amendment 2026-11-24 (M2b): vocabulary 1.0.0 frozen

Researcher decision 2026-11-24 (with a recorded exception to the read-only rule for
`docs/spec/`): `docs/spec/vocab_v1.0.yaml` is added and becomes the real vocabulary; v0.3 and
the earlier versions stay unchanged and listed in `SHA256SUMS`.

- **Content unchanged from v0.3.** Enums, hard rules, regions, concepts, question sets, lexicon
  phrases and evaluator mappings are v0.3's; what the code reads (concepts, question sets,
  lexicon, negation cues) is identical, so runs behave as with v0.3. Only status fields change
  (header C14-C17): version 1.0.0 and `frozen: true`; every `review: pending_clinical` becomes
  `review: researcher_defined` (no clinical sign-off; a stated limitation); `lexicon.status:
  frozen` with `round_trip_test.result` (counts for both lexicons and both evaluators, and the
  limitations); `lexicon.second_lexicon` names `config/lexicon_second.yaml` and its SHA-256
  (that file is frozen too); every open item has a resolution.
- **Defaults follow.** Every script default, the web API setting and the test vocabulary point
  at v1.0. The seed graph `seed-v0-draft` is re-registered with `vocabulary_version` 1.0.0 (its
  only change); it becomes `seed-v1` with the frozen vocabulary hash at M3. The webapp fixtures
  are regenerated.

**Tests:** `tests/integration/test_vocab_v1_0.py` (frozen metadata, content equal to v0.3,
reviews, round-trip record, second-lexicon hash, resolutions); `test_vocab_v0_3.py` now reads
the v0.3 file itself.
