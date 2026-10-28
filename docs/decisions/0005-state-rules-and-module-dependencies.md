# 0005 — Evidence-record rules; amendment to module dependencies

- **Date:** 2026-10-19
- **Status:** draft
- **Spec:** §4.1, §4.5 hard rules 1–6, §5.2, §5.3, §7.2; vocab `hard_rules` R1, R2, R6, `NO_FINDING.rule`; D3, D5, D10, D12, D13; decisions 0001–0004

## Context
`src/chestxpg/state/rules.py` implements the evidence-record rules: recording region
answers, marking regions `not_assessed`, the R6 bilateral merge, `study_normal` (D5) and
the negatives the writer may state. The spec leaves the merge of differing assertions,
the fields of a merged entry, pairing, the precedence of `study_normal` cases and a region's
status over a path open. The Phase 0 dependency rule (decision 0002: `state` imports only
`enums`) does not allow the rules to take question sets or the vocabulary.

## Decision
**Amendment to decision 0002 (dependency direction).** `state.rules` imports `vocab`
(`QuestionSet`, `Vocabulary`). There is no cycle: `vocab` imports only `enums`. The other
`state` modules still import only `enums`. The 0002 graph becomes
`enums ← vocab ← state.rules`; `enums ← state.models` is unchanged.

**Interface** (`chestxpg.state`, additive; existing models unchanged):
- `ParsedAnswer(region, concept, assertion, side, zone, severity, other_text, from_yes_no)`:
  one answer from a validated `region_findings_v2` output; the executor builds it.
- `record_region_answer(state, node_id, covers, question_sets, parsed_entries, call_id, *, input, vocab, crop_side=None) -> RecordResult(state, dropped)`.
  `question_sets` holds one `QuestionSet` per covered region, in `covers` order (a mismatch
  is a `ValueError`); `input` fills `EvidenceEntry.input`; `vocab` and `crop_side` check
  sides (amendment "Review of PR #4").
- `mark_not_assessed(state, covers, question_sets, reason) -> State`.
- `merge_bilateral(state, *, vocab) -> State`,
  `derive_study_normal(state, *, vocab) -> StudyNormal` (`vocab` required),
  `writable_negatives(state, vocab) -> list[EvidenceEntry]`,
  `unanswered_pertinent_negatives(state, vocab) -> dict[str, list[str]]`,
  `yes_no_side(vocab, region, concept, *, crop_side=None) -> Side`,
  `concept_query_status(state, region, concept) -> ConceptQueryStatus`.
- Every function returns a new `State` (deep copy) and leaves its input unchanged. Entries
  are built only through the `EvidenceEntry` constructor (`replace()` where one changes).
- `ConceptQueryStatus` is mirrored in `chestxpg.enums` and checked against the vocabulary
  by `tests/integration/test_vocab_enums.py` and the loader's `enum_mismatch` check. This
  supersedes decision 0001's note that `concept_query_status` was not mirrored yet.

**Recording (R1; §4.5, D3, D12).**
- `queried_concepts` for a region r is r's **own** question set, also for a merged node:
  the schema is per (region, concept), so the VLM answers only about concepts r asks.
- An answer is dropped and returned in `dropped` with a reason, checked in this order:
  `region_not_covered` (region not in `covers`); `concept_not_in_set` (concept not in that
  region's set for the answer's channel: `finding_concepts` for a findings answer,
  `yes_no_concepts` for a yes/no answer); `absent_not_asked` (`absent` from the findings
  list). So `absent` is kept only for an explicit yes/no question about that concept in
  that region. An `absent` yes/no answer for an asked but non-pertinent concept is
  `concept_not_in_set`: no yes/no question was asked for it.
- Entry IDs are `<call_id>:<index>`. `RegionState.n_calls` is not changed: the executor
  owns call counting.

**Region status over a path (S6).**
- A successful read sets `assessed` (assessed wins on a re-read), adds the region's set
  to `queried_concepts` and removes it from `not_assessed_concepts`.
- A failure on a region not yet assessed sets `not_assessed` with all its question-set
  concepts. A failure on an assessed region keeps it `assessed` and adds only its
  unqueried concepts. Evidence is never removed, so an explicit `absent` from an earlier
  read is kept.
- `reason` must be `parse_fail` or `refused` (§5.2); it is checked, not stored (the
  executor logs it).

**Writable negatives (§4.5 rule 3, R3).** Entries that are `absent`, of a pertinent-negative
concept, queried in a region whose status is `assessed`.

**Bilateral merge (R6, §4.5 rule 5).**
- **Pairing (S4):** by side, never by region name. A concept is merged only with exactly one
  right and one left `present_*` entry and no existing `bilateral` entry; other cases stay
  unmerged for the verifier. The merge is idempotent. `indeterminate` and `absent` entries
  are never merged.
- **`OTHER` is never merged:** two OTHER entries are free text, not the same concept, even
  if their text matches.
- **Assertion (S1):** the less certain of the two (`present_definite` + `present_probable`
  → `present_probable`), consistent with the conservative stance of V1.
- **Fields (S3):** `entry_id = merge:<right_id>+<left_id>`; `side = bilateral`;
  `derived_from = [right_id, left_id]`, `call_id = None`; support from both sources;
  `severity` kept if equal, else `n/a` (`SEVERITY_NA`, §4.1/D13); `source_node` and
  `input` the shared value, else `<right>+<left>`.
- **Zone exception:** if the sides disagree, `zone = n/a`, even when `n/a` is not in the
  concept's zone list. Per-concept zone lists constrain VLM output; a derived entry is not
  VLM output. The lexicon omits `n/a` zones from the sentence.
- **Region:** the right-side source's region. It must **never be used for attribution**;
  attribution goes through `derived_from` to the source entries (§7.2, D10). The
  `_bilateral_entry` docstring says so.

**`study_normal` (D5, §4.5 rule 4).** `false` if any entry is `present_*` or
`indeterminate`; else `undetermined` if any region is `not_assessed` or still `pending`;
else `true`. `OTHER` entries count.
- **Deliberate interpretation (S2):** a present finding with a region `not_assessed` gives
  `false`, because a known finding already makes the study not normal. This departs from
  the literal ordering of the vocab's `NO_FINDING.rule` ("undetermined if any region is
  not_assessed; else false"), which reads as giving `undetermined`.
- The same precedence applies to a `pending` region: a present finding gives `false`.
- **Flag for vocab v0.2:** revise the `NO_FINDING.rule` wording to state this precedence
  and the unanswered-pertinent-negative extension (amendment "Unanswered
  pertinent-negative questions"). `docs/spec/` is not edited here.

## Alternatives considered
- One union question set per merged node for `queried_concepts` — would record a region as
  having "queried" concepts it never asks (e.g. a lung concept in pleura).
- `state.rules` taking a `Protocol` instead of `vocab` types — keeps 0002 literal but
  duplicates the `QuestionSet`/`Concept` shapes.
- Reporting drops through a mutable out-parameter, or logging from `state` — the first is
  awkward; the second would make `state` depend on `tracing`.
- Merging with the more certain assertion, or not merging differing assertions — the first
  overstates; the second contradicts R6 as worded.
- Merging only within one region — two lung nodes would never merge.
- `study_normal = undetermined` when a finding is present and a region is not_assessed —
  follows the vocab text literally but discards a known fact.

## Consequences
- Executor (module 7): build `ParsedAnswer`s from validated output (yes/no answers
  with `yes_no_side`), pass one `QuestionSet` per covered region and `vocab=` (and
  `crop_side=` for a side-crop read) to `record_region_answer`, log `dropped` (§5.2
  `concept_unmapped` where it applies) and the `mark_not_assessed` reason, count
  `n_calls`, run `merge_bilateral(state, vocab=...)` in RECORD and store
  `derive_study_normal(state, vocab=...)` in `state.derived`.
- Writer: write a merged entry instead of its two sources (they stay in the evidence for
  traceability); state negatives only from `writable_negatives`.
- Writer (7b), unsided negative: the lexicon negative `"No {display}."` has no side, so
  it may be written for a concept only if **every** region whose yes/no list includes
  that concept answered `absent`, and **no** entry for that concept anywhere is
  `present_*` or `indeterminate`; it is written once per concept; otherwise no negative
  is written. A partial or contradicted negative would overclaim (e.g. lung_left
  `absent` + lung_right `present` must not give "No pneumothorax." next to "There is
  right pneumothorax.").
- Aggregator (§7.2): attribute merged entries through `derived_from`, never through the
  merged entry's `region`.
- Vocabulary v0.2: revise `NO_FINDING.rule` wording (S2 and the unanswered-pertinent-
  negative extension); add a **sided negative phrase** to the lexicon (e.g. for "no
  left pneumothorax"), which needs the D14 round-trip test before it is frozen.
- If the verifier variants (§20 #22) need other pairing rules (e.g. a zoom read plus a
  region read on one side), revisit S4 here.

## Amendments

### 2026-10-19 — Unanswered pertinent-negative questions
**Problem.** Yes/no answers need not be complete (decision 0004), and a reply with no
findings and no yes/no answers still marks the region `assessed`. With every region read
that way, `derive_study_normal` returned `true`: a study called normal with every negative
question unanswered — a quiet form of the hollow-coverage threat (spec §16).

**Decision.**
- `unanswered_pertinent_negatives(state, vocab) -> dict[str, list[str]]`: per assessed
  region, the yes/no questions of its vocabulary question set that were not queried there
  or got no entry (any assertion, findings list or yes/no). For tracing as a per-region
  process measure, and as a D5 input. (Reference set revised in "Review of PR #4".)
- `derive_study_normal`: any unanswered pertinent-negative question gives `undetermined`
  instead of `true`. A known finding still gives `false` (S2). This extends D5 beyond §4.5
  rule 4 — a research rule change, agreed with the reviewer (Bilal), 2026-10-19,
  including the stricter reference set below. `vocab` was first optional; it is now
  required (see "Review of PR #4").

**Open for the executor.** §5.2 treats an empty reply as a refusal. A structurally empty
reply is the correct answer for a normal region without yes/no questions (airway, bones,
devices) but not for a region that has them. Proposed, not decided: an empty reply from a
region with yes/no questions counts as `refused`.

### 2026-10-19 — Same-side duplicates (notes for the writer and verifier, 7b)
S4 leaves two same-side `present_*` entries of one concept unmerged, and then no bilateral
entry forms for that concept either. The real vocabulary already produces this:
PNEUMOTHORAX is asked by lung_right, lung_left and pleura, so a right pneumothorax read in
lung_right and in pleura gives two right entries, and an `absent` answer in both gives two
writable negatives. The writer must not state one finding (or one negative) twice; the
verifier handles disagreeing duplicates as conflicts (§5.4). For ZOOM, PROBE and
SECOND_READ, consider attaching the result as `support` on the existing entry
(`support[].source` already has `vlm_crop`, `probe`, `classifier`, §4.1) instead of a new
entry.

### 2026-10-19 — Review of PR #4
**Merge scope (blocker 1; S4).** Vocab R6 covers "both lung nodes (or both pleural-side
nodes)", but the merge paired any concept with a right and a left entry: with
`vocab_v0.1.yaml`, right + left FRACTURE or SUPPORT_DEVICE became one "bilateral" entry and
wrong report text. Now only entries whose **side was fixed by the read** are merged: the
entry's region allows that single side for the concept (`Vocabulary.allowed_sides`, so
lungs). Region names are still never used; a test renames the regions to check it. Every
right/left `present_*` entry of the concept must be side-fixed, else nothing is merged.
**Open question:** pleural-side nodes on side crops are not merged yet, because an entry
does not record its crop side and crop/input naming is open (decision 0003 open item 1).
Until it is decided they stay two sided entries (correct text, less compact).

**Side check (follow-up).** `record_region_answer` takes `vocab` and `crop_side` and drops
answers whose side the region or crop does not allow (new reason `side_not_allowed`,
checked after the other three). A findings answer's side must be in
`vocab.allowed_sides(region, concept, crop_side=...)`; a yes/no answer (yes/no questions
ask no side) must carry `yes_no_side(...)`: the region's or crop's single side if it fixes
one, else `n/a`. An invalid crop side for a covered region is a `ValueError`.

**Meaning of a yes/no entry's side.** It records the **scope of the question**, not a
side the VLM reported: the region's side when the region fixes one (a lung, also on a
full-image read), the crop's side on a side-crop read, and `n/a` when neither fixes it
(e.g. a full-image pleura read). So an `absent` from lung_left means "no pneumothorax
in the left lung", not "no pneumothorax". The writer rule in Consequences follows
from this.

**`study_normal` (blocker 3).** `vocab` is a required keyword of `derive_study_normal`
(and of `merge_bilateral`). A state that lacks any vocabulary region, including an empty
state, is `undetermined`. `unanswered_pertinent_negatives` now takes the vocabulary's
yes/no set per region as the reference, so a pertinent negative that an assessed region
never queried also counts as unanswered.

**Tests (blocker 2 and follow-ups).** The R1 test now puts an `absent` entry in the state
and checks, for all 9 (region status × query status) cases, that `writable_negatives`
returns it and `derive_study_normal` is `true` only for (assessed, queried). Each of
twelve deliberately broken versions of the rules (incl. the five from the review)
fails at least one test.

### 2026-10-29 — `RegionState.n_calls` removed
`RegionState.n_calls` was never incremented: the executor counts calls in the call log
(`node_id`), and the "count `n_calls`" note for the executor above was never acted on. The
field is removed (Spec v0.7 §4.1; V7-16). Per-node calls come from the call log
(`measures.per_node`). Region snapshots in run logs of schemas 1 and 2 still hold the key;
`RegionState` drops it when reading, so those logs stay readable. `record_region_answer`
and `mark_not_assessed` no longer copy it.

### 2026-10-29 — Vocabulary v0.2 resolves the wording flags
Vocabulary v0.2 (spec v0.7 §4.5, V7-1) rewords `NO_FINDING.rule` to the implemented order
(C2: a known finding gives `false` first, then `undetermined` for a missing, unassessed or
unanswered region), so the S2 "deliberate interpretation" no longer departs from the file.
It also adds the sided negative phrase `lexicon.absent_sided` (C3) with `writer_use:
not_enabled`: the writer still states unsided negatives only (R3w). When a sided negative
may be written is open (vocabulary open item V13). No behaviour change.
