# 0020 — Region-read prompt variants and the smoke comparison

- **Date:** 2026-11-19
- **Status:** draft
- **Spec:** v0.7 §3.2, §4.5, §9.1, §9.4, §12.3; template design v0.1 §2 (G1-G9).

## Context
On public images, arm D's region reads call findings that neither arm A nor the images'
labels give: in the 16 smoke studies of the last rerun, the heart read called cardiomegaly in
every one, and arm A in none. Arm A's single pass and arm D's reads share the model, so the
region-read prompt is the first suspect. Three changes to that prompt could be tried, alone
or together:

- asking the model to describe the region before the structured answers;
- listing "absent" first among the assertion values and asking for seen findings only;
- not repeating a yes/no question's concept in the findings list, where the model can call
  it present a second time.

The template format had no way to express a variant of a set short of copying the whole file,
and the field builders always listed every finding concept and injected the request's schema
as it is.

## Decision

### Template-set format additions (`models/templates.py`)
- **`extends: <file name>`:** a set may vary another set in the same folder.
  - Its templates and fragments are the base's, each replaced where the variant gives its
    own. A base template is expanded with the variant's fragments.
  - Its tools are the base's; a variant that lists tools is refused.
  - One level only: a base that extends another is refused, as is a name with a folder in
    it, or the variant's own name.
  - The set's SHA-256 is over the base file's bytes, then the variant's, so a change to
    either changes it.
  - A placeholder base keeps the placeholder refusal.
- **`options:`** switches how the field builders render region reads. Both are off by
  default, and any other key or a value that is not true or false is refused.
  - `region_description`: the injected schema gets `"description": {"type": "string",
    "minLength": 1}`, first in `properties` and first in `required`.
  - `region_findings_without_yes_no`: a concept that a covered region asks as a yes/no
    question is left out of that region's findings list and out of the schema's findings
    branches. The question stays. A region with no findings branch left would get the
    empty-list schema, but every region keeps OTHER.
  - Only region reads change; targeted reads, the quality check and the text roles ignore the
    options.
- **The template hash** covers the options when one is on. A set without options hashes as
  before, so existing logs keep their hashes.
- **The description is never used.** Replies are not validated as a whole against the
  schema. The parsers read `findings` and `yes_no` only, so the description is logged with
  the raw and parsed reply and changes no evidence. A test checks that a reply with a
  description gives the same evidence as one without.

### The variants (`config/templates/region_v1.yaml` … `region_v3.yaml`, all `status: draft`)
Each extends `templates_v0.1.yaml` and overrides the three region templates
(`assess_region:*`, `assess_region:*+*`, `assess_region:*:crop_*`). Their strict retries are
derived from these, as before. Every other template is V0's text, which a test checks.

| Name | Set ID | Changes |
|---|---|---|
| V0 | `templates-v0.1` | the draft set itself |
| V1 | `templates-v0.1-region-v1` | `region_description`; before Part 1: *Begin your reply with "description": one or two sentences, in plain words, on what you see in this region of this image. Then give the findings and the answers below.* (*these regions* in a merged read) |
| V2 | `templates-v0.1-region-v2` | `region_findings_without_yes_no`; after the Part 1 heading: *Report a finding only if you can see it in this image.*; the assertion values with "absent" first (new fragment `assertions_absent_first`; the targeted reads keep `assertions`); Part 2 says its concepts are not in the findings list and are answered there only |
| V3 | `templates-v0.1-region-v3` | V1 and V2 (the fragments repeated, as a set extends one base) |

- **Part 2 in V2.** The line is added because the OTHER rule says to use OTHER for an
  abnormality that is not on the list. Without it, a question's concept left out of the list
  could come back as OTHER.
- **The schema's yes/no answer values** keep the vocabulary's order (`absent` last). Only
  the wording lists "absent" first.
- **Rules G1-G9 are kept.** The new lines are neutral (G1), show no earlier answer (G3), keep
  the patient-side system part (G4), and pass the B8 linter. Schemas are still injected,
  never written in a template.
- **Names:** `TEMPLATE_SET_NAMES` maps V0-V3 to their files, and
  `named_template_set(name, folder)` refuses any other name.

### The smoke comparison (`scripts/smoke_test_models.py`)
- **`--template-sets V0,V1,V2,V3`** (any of them, in the order given) runs arm D once per set,
  on the same images and the same loaded models.
  - `ModelBackends.with_templates` gives the backends again with another set, re-using the
    engines and the classifier.
  - Each run is `smoke-D-<name>-<stamp>`, and its manifest records the set (`templates`) and
    its name (`template_set_name`).
  - Arm A runs once, on the first set. Its template is V0's in every variant.
  - The option cannot be combined with `--templates`, and an unknown name is refused before
    any model loads.
- **The summary per set** prints, besides the existing counts and timings:
  - for each concept a region read lists or asks (OTHER last), the studies whose reads said
    present, indeterminate, absent, or nothing;
  - the zooms' answers;
  - the calls per study.

  With several sets, a table compares them side by side. Arm D's summary prints the
  read-outcome table with a single set too.
- **Read outcomes** (`chestxpg.tracing.read_outcomes`) come from the call log's parsed
  replies, so they show what the prompts drew before the verifier changes anything.
  - **Region reads:** the OK calls at ASSESS_REGION nodes (by the manifest's node types).
  - **Per concept and study:** present (definite or probable) beats indeterminate, which
    beats absent, which beats not read. Findings and yes/no answers count alike. Only the
    exact concept ID counts.
  - **Zooms:** each ZOOM call counts once, by its assertion, or as `unparsed` when no
    assertion can be read.

### Methodology
The region-read wording is chosen on PILOT counts only (spec v0.7 §9.4), and each change is
recorded with those counts (§4.5).

- **What a public-image result is:** a diagnostic. It says which variants are worth carrying
  into PILOT, never which one is better, and it chooses no wording.
- **No selection yet:** the variants stay drafts, and V0 stays the set the pilot runner uses.

**DRAFT markers introduced:** none. The variants are drafts as files (`status: draft`).

## Alternatives considered
- **Four full copies of the set:** rejected. The copies would drift apart outside the region
  reads, and a test would have to prove they had not.
- **A prompt-only V2:** telling the model not to repeat question concepts would leave them in
  the schema's findings branches, so the schema would still offer what the wording withdraws.
- **Parsing the description, or checking it against the findings:** rejected. It would be a
  new input to the evidence, and would be compared only after a variant is chosen on PILOT.
- **A variant option for the pilot runner:** not needed until a variant is carried into
  PILOT.

## Consequences
- **Choosing a variant on PILOT:** record the counts, then either fold its wording into the
  draft set or freeze the variant with its base (a frozen variant needs its base frozen
  too).
- **The smoke script's default:** `--templates` now has no default in argparse. Without
  either option the placeholder set is used, as before.
- **The template-hash change:** a new set with an option on gets new template hashes. V0's
  hashes are unchanged.

## Amendments

### 2026-11-19 — V4: findings tied to the description, and the heart's width (researcher decision)
**Problem.** V3's descriptions, logged on public images, showed two kinds of over-call:
- **The answer contradicts the reply's own description:**
  - the mediastinum was described "without significant widening" and answered enlarged;
  - fractures were answered where the description listed anatomy only;
  - consolidation was described as "possible" and answered `present_definite`.
- **The description is itself the over-call:** the heart was described as enlarged on films
  whose labels have no cardiomegaly.

**Decision.** `config/templates/region_v4.yaml`, named V4 (`templates-v0.1-region-v4`,
`status: draft`), is V3 with three lines and nothing else. It has V3's options and repeats its
fragments, since a set extends one base only.
- **After "Report a finding only if you can see it in this image."** in Part 1: *Report a
  finding only if your description names it.* (fragment `described_only`). It concerns the
  findings list; the yes/no answers are reached by the next line only.
- **After the assertion values**, which Part 1 and Part 2 both use: *If your description says
  possible, use present_probable or indeterminate.* (fragment `possible_rule`).
- **In a read that covers the heart**, after the description line: *In your description, say
  whether the cardiac silhouette is wider than half the chest width.* (fragment `heart_width`).
  In a merged read it reads *In your description of the heart, …* (`heart_width_merged`).
  **[CLIN]**: the criterion and its wording need clinical sign-off.
  - **How the heart read gets its own text:** an exact template ID wins over a pattern. V4
    gives `assess_region:heart` its own template.
  - **Merged reads:** `assess_region:heart+*`, `assess_region:*+heart` and
    `assess_region:*+heart+*` (one YAML anchor) win over `assess_region:*+*` because a
    longer pattern wins. No graph merges the heart yet, but B7 accepts any merge.
  - The strict retries are derived from these, as before.
- **Unchanged:**
  - rules G1-G9 hold and the wording passes the B8 linter;
  - the code still never reads the description;
  - V0-V3 are unchanged.
- **The methodology is unchanged:** a public-image result says which variants to carry into
  PILOT, where the wording is chosen (§9.4).

**Tests:** `tests/integration/test_region_variants.py`:
- every region read, with its strict retry, is V3's prompt plus these lines and nothing else;
- the two lines' places;
- the heart lines in the heart read and in merged reads with the heart, and in no other read;
- merged reads with the heart render and parse in every variant.

`tests/unit/models/test_templates.py`: the named sets are V0-V4.

### 2026-11-20 — The VLM per run, and the label check per model and set (researcher decision)
**Problem.** MedGemma-4B should run the same template sets as Qwen2.5-VL, and the NIH label
check should be read per model and per set. Two things stood in the way:
- **The VLM:** the smoke script took it from the models configuration alone, so another VLM
  meant a second copy of the whole configuration.
- **The run the check reads:** `compare_smoke_labels.py` took "the latest" arm D run as the
  last by name. A named set's run (`smoke-D-V4-…`) sorts after an unnamed one
  (`smoke-D-2026…`) whatever their times, and there was no way to choose a set.

**Decision:**
- **`--vlm <file>`** (smoke script): a YAML file with a `vlm` section and nothing else, in
  the configuration's format. It replaces the configuration's `vlm`; the roles, text models and
  classifier are kept. The result is validated like any configuration, so a text model or a
  revision that is not a commit is refused before any model loads. The manifest records the
  VLM, as before. Each VLM gets its own `--out` folder, so run names do not change.
- **`compare_smoke_labels.py`:**
  - **Which runs:** the newest run is found by the time stamp that ends its name, then by
    name. `--set <name>` takes the newest arm D run of that set (`smoke-D-<name>-*`); a set
    without a run is refused.
  - **The header** names the VLM that arm D's manifest records.
  - **The counts** split each arm's count for a concept with an NIH label as "on
    NIH-labelled images / on the others", so a set with as many labelled images as unlabelled
    ones shows hits and over-calls apart. A concept without an NIH label keeps its total.
  - **Still a sanity check** on public images, not an evaluation.

**Tests:**
- `tests/integration/test_smoke_models.py`: the VLM replaced and the rest kept; the sets run
  with it; files that are not one vision model refused.
- `tests/integration/test_compare_smoke_labels.py`: `--set`; the newest run by time, not by
  name; a set without a run refused; the split counts; the VLM in the header.

### 2026-11-20 — A smoke run with the quality flags ignored (researcher decision)
**Problem.** On 16 public NIH images, MedGemma-4B's arm D reports were lists of "Possible …"
sentences. The run logs trace this to QUALITY_CHECK:
- **The flags:** on every image MedGemma rated the projection PA, rotation none, and
  inspiration and penetration adequate, yet listed 5-7 of the 7 coverage regions in
  `affected_regions`.
- **The region reads:** each flagged region's prompt gets the quality note (F-QUALITY-NOTE),
  which allows "indeterminate" where quality prevents a confident answer. 243 of the 303
  answers in flagged regions were indeterminate (V3), against none of the 17 elsewhere.
- **The verifier** hedged the remaining `present_*` entries there (spec v0.7 §5.4), and no
  negative was written for those regions (R3w).

So the V3 and V4 wording was barely seen on MedGemma.

**Decision.** The smoke script takes `--ignore-quality-flags`, a **SMOKE-ONLY diagnostic**:
- **What it does:** QUALITY_CHECK runs and its call is logged with the reply as given. Its
  region flags are then cleared, so the state stores the quality fields but no flag.
- **Its effects:** no region read gets the quality note, the verifier hedges nothing for
  quality, and stateable negatives may be written.
- **Where:** the script wraps the standard runner for that node type alone. The pipeline,
  its runners and the seed graph are unchanged.
- **Provenance:** every arm D manifest of such a run records `quality_flags_ignored: true`. The
  script prints `QUALITY FLAGS IGNORED`, and `compare_smoke_labels.py` says so in its header.
  Such a run gets its own `--out` folder.
- **Not a pipeline option:** whether and how quality flags are kept is the quality check's own
  design (spec v0.7 §3.2). This option only shows what the region reads say without them.

**Tests:**
- `tests/integration/test_smoke_models.py`:
  - by default the flags are kept and no negative is written;
  - with the option the flags are cleared, the fields kept and the quality reply logged as
    given, and negatives are written;
  - the manifest and the printout say so, for every template set.
- `tests/integration/test_compare_smoke_labels.py`: the header says so only for such a run.

### 2026-11-20 — What was said and what was kept; "Possible" apart (researcher decision)
**Problem.** On 16 public NIH images, the smoke script's read table and the NIH label check
disagreed. For example, MedGemma-4B's V3 reads said the enlarged cardiomediastinum was present
on 15 studies, and 1 kept it. The table counted the parsed replies, before the item parser and
the verifier, while the check counted the final evidence. And the check's "D report" column
counted "Possible …" sentences (indeterminate) as calls, so MedGemma's hedged reports looked
like calls of every concept.

**Decision:**
- **`read_outcomes` (tracing)** also returns `kept`: the same per-concept count over each
  study's final evidence (the strongest assertion of its entries, else none). `concepts` still
  counts what the replies said.
- **The smoke script** prints both on each concept's line ("what the replies said | what the
  evidence kept"). Its comparison of sets has a "said" and a "kept" column per set; the zooms
  and the calls per study are counted once.
- **`compare_smoke_labels.py`:**
  - "D report" counts the concepts of finding sentences that state them present (definite or
    probable);
  - a new "D possible" counts those of "Possible …" sentences;
  - a sentence states the least certain assertion of the entries it cites, as the writer
    writes it.
- **Still a sanity check** on public images, not an evaluation.

**Tests:**
- `tests/unit/tracing/test_read_outcomes.py`: what the evidence kept, counted as the replies
  are.
- `tests/integration/test_smoke_models.py`: both counts, in the summary and the comparison.
- `tests/integration/test_compare_smoke_labels.py`: stated and possible sentences apart; a
  sentence's least certain entry decides.

### 2026-11-20 — V4 without the heart-width line (researcher decision)
**Problem.** Run on 16 public NIH images (8 "No Finding"), V4's heart-width line made the
heart read worse:
- **The descriptions echoed the question.** Qwen2.5-VL-7B described the cardiac silhouette as
  "widened" on 12 of 16 images, mostly in the question's words ("extending beyond half the chest
  width") or in words that say nothing of size ("beyond the midline of the chest").
- **The calls followed:** cardiomegaly on 11 of the 14 images without an NIH cardiomegaly
  label, against 8 with V3.
- **The two other lines did what they say:** each of the four heart descriptions that read
  normal was answered absent, and "possible" descriptions were answered `present_probable`.

**Decision.** V4 is V3 with two lines: *Report a finding only if your description names it.*
and *If your description says possible, use present_probable or indeterminate.*
- **Removed:** the `heart_width` and `heart_width_merged` fragments, the
  `assess_region:heart` template and the merged-heart patterns (`assess_region:heart+*`,
  `*+heart`, `*+heart+*`). The heart read falls back to `assess_region:*` and a merged read
  with the heart to `assess_region:*+*`, as in V3.
- **The [CLIN] item** on the width criterion's wording is closed, since no prompt asks it.
- **V4's hashes change.** V0-V3 are unchanged.

**Tests:** `tests/integration/test_region_variants.py`:
- every region read, merged reads with the heart and the strict retries included, is V3's
  prompt plus the two lines and nothing else;
- no V4 read asks about the cardiac silhouette's width.

### 2026-11-20 — `--quality-flags` replaces `--ignore-quality-flags` (researcher decision)
The quality flags are a pipeline option now (decision 0010, amendment 2026-11-20, "Quality
flags advisory"), so the smoke script's wrapper and its `--ignore-quality-flags` are gone.
- **`--quality-flags advisory`**, the default as in the P0 runner, logs and counts each flag
  without applying it.
- **`--quality-flags hedge`** applies the flags.
- **The manifests** record `quality_flags`, and the script prints the mode.
- **`compare_smoke_labels.py`'s header** says it too:
  - "ignored (diagnostic run)" for a run of the earlier option;
  - "not recorded" for older runs, which applied their flags.

**Tests:**
- `tests/integration/test_smoke_models.py`:
  - advisory by default, with negatives written and every flag logged;
  - hedge applies the flags;
  - the mode in the printout and in every set's manifest;
  - an unknown mode and the old option are refused.
- `tests/integration/test_compare_smoke_labels.py`: the header for both modes and for older
  runs.

### 2026-11-23 — The checklist option and V5 (researcher decision, task 3d)
**Problem (P0, 50 MIMIC PILOT studies, MedGemma-4B, V3, quality flags advisory).** The lung reads
returned the findings list with one assertion: in the left lung ATELECTASIS, EDEMA, LUNG_LESION
and LUNG_OPACITY were each indeterminate 24 and present_definite 8 times. Findings-list concepts
were called far more often than the references name them, while yes/no concepts were not. 23 of
42 guidance calls were discarded for naming findings, and 13 controller choices were not
admissible.

**Decision.**
- **Option `region_findings_checklist`** (off by default): the injected schema gains, per
  covered region with a listed concept other than OTHER, one findings branch answering one of
  those concepts `not_seen`, with region, concept and assertion only. The parser skips such
  items (decision 0010, amendment 2026-11-23). A set with the option on hashes differently.
- **V5** (`region_v5.yaml`, `templates-v0.1-region-v5`, `status: draft`) is V3 with the option and
  a Part 1 that asks one item per listed concept, answered present_definite, present_probable,
  indeterminate or not_seen; the assertion list adds not_seen ("findings list only"). V3's
  description, seen-only line, "absent" first and yes/no concepts left out of the findings stay.
- **V5 also rewords two text templates**, the first variant to do so (researcher decision O4,
  so that one round tests both): `guidance_v1` names optional checks only by step ID, names no
  finding, and suggests only a step the current step leads to directly; `controller_v1` does
  not choose an action the advice suggests but the list does not hold. The advice post-check is
  unchanged.
- **`TEMPLATE_SET_NAMES`** adds V5, so `--template-sets V5` and `named_template_set("V5")` work.
- **Judged on PILOT counts only** (`scripts/pilot_counts.py`, decision 0019 amendment
  2026-11-23); evaluator scores are reported at the end of the round, never optimised.

**Tests:** `tests/unit/models/test_fields.py` (the branch per region, none without the option,
none for a region listing only OTHER), `tests/integration/test_region_variants.py` (V5 renders
and parses every region read; only guidance and controller differ outside them; a reply
answering every concept not_seen is valid and records nothing), `test_template_library.py` (V5's
options, Part 1, guidance and controller wording, the B8 linter), `tests/unit/models/test_templates.py`.

### Amendment 2026-11-23 (task 3d iteration 2): V6, one item per concept

Iteration 1 on PILOT (V5, arm D, 50 studies) showed two format problems. First, V5's schema gave
each listed concept two item shapes: one with an assertion, and one answered not_seen. The model
often gave both. The parser drops the not_seen item, so the seen one stood; for example, the
bones read gave 103 FRACTURE items in 49 reads. Second, the pleura, whose two concepts are both
yes/no questions, had a checklist that listed only OTHER, and the model answered OTHER in 35 of
50 reads.

- **Option `region_checklist_one_item`** (off by default; a set that turns it on must also turn
  on `region_findings_checklist`, or the set is refused). With it, not_seen is one more value of
  each listed concept's own assertion, not a branch of its own, so the schema offers one item
  shape per concept. A conditional (`if`/`else`) makes side and zone required only when the
  answer is not not_seen. OTHER's branch never takes not_seen. The parser is unchanged: a
  not_seen item is still dropped without a failure, whatever other keys it carries.
- **Field `findings_part`:** a region read may render Part 1 from a fragment. It is
  `findings_part` (or `findings_part_merged`), or `findings_part_other_only` (or
  `findings_part_other_only_merged`) when no covered region lists a concept other than OTHER.
  The other-only form asks for an item only for an abnormality that Part 2 does not ask about.
  Sets without the field are unchanged.
- **V6** (`region_v6.yaml`, `templates-v0.1-region-v6`, `status: draft`) is V5 with the option
  and Part 1 rendered through `findings_part`. It says "exactly one item for each concept", and
  the side line has one wording for full-image and crop reads ("n/a" only where it is listed).
  Guidance and controller are as in V5. `TEMPLATE_SET_NAMES` adds V6.

**Tests:** `tests/unit/models/test_fields.py` (one branch per concept with not_seen, side and
zone needed only when seen; the option refused without the checklist; the other-only Part 1),
`tests/integration/test_region_variants.py` (V6 renders and parses every region read; a reply
with one not_seen item per concept is valid and records nothing; the pleura's Part 1 asks only
for OTHER; V6 is V5 with the option), `tests/unit/models/test_templates.py`.

### Amendment 2026-11-23 (task 3d iteration 3): V7, OTHER at most once per region

Iteration 2 (V6, arm D, PILOT 1–50) raised OTHER to 31% of entries (V5: 5%): 118 OTHER items
in 50 airway reads and 82 in 49 bones reads.

- **Option `region_other_at_most_once`** (off by default): the injected schema holds at most one
  OTHER item per covered region (`contains` the region's OTHER, `maxContains` 1). The parser is
  unchanged, so a reply with more OTHER items is still read as before.
- **V7** (`region_v7.yaml`, `templates-v0.1-region-v7`, `status: draft`) is V6 with the option
  and an OTHER rule that says OTHER may be used at most once, only for an abnormality not on the
  list, and never for a structure that looks as expected. This is the fragment `other_rule` and
  the merged read's own lines. `TEMPLATE_SET_NAMES` adds V7.

**Tests:** `tests/unit/models/test_fields.py` (one OTHER per region accepted, two in one region
refused, several without the option), `tests/integration/test_region_variants.py` (V7 renders
and parses every region read and passes the linter; V7 is V6 with the option and the rule),
`tests/unit/models/test_templates.py`.

### Amendment 2026-11-24 (task 3d round 2): V8

With vocabulary v0.3, the heart, bones and airway reads list only OTHER, and the airway read asks
no question. V7's OTHER-only Part 1 said the region's concepts are asked in Part 2, which is
not true for the airway read. **V8** (`region_v8.yaml`, `templates-v0.1-region-v8`, draft) is V7
with an OTHER-only Part 1 that does not name Part 2: an item only for an abnormality no question
asks about. Everything else is as in V7. `TEMPLATE_SET_NAMES` adds V8.

**Tests:** `tests/integration/test_region_variants.py` checks that V8 renders and parses every
region read and passes the linter, that V8 differs from V7 only in the two fragments, and that
the airway read has no Part 2.

### Amendment 2026-11-24 (task 3d round 2): V9

On PILOT 101–150 the V8 airway read, which asks no question and lists only OTHER, gave an OTHER
item in 50 of 50 reads, even with one OTHER item per region kept (decision 0010 amendment
2026-11-24). **V9** (`region_v9.yaml`, `templates-v0.1-region-v9`, draft) is V8 with an OTHER-only
Part 1 that asks for the decision first: a structure that looks as expected is not an
abnormality; with none, the reply gives `"findings": []`; with one, one OTHER item whose text
names the abnormality. The wording states what is and is not an item and makes no statement of
how often either answer is right (template rule G1). Everything else is as in V8.
`TEMPLATE_SET_NAMES` adds V9.

**Tests:** `tests/integration/test_region_variants.py` checks that V9 renders and parses every
region read and passes the linter, that V9 differs from V8 only in the two fragments, and that
an airway reply with an empty findings list parses with no failure and no entry.

### Amendment 2026-11-24 (task 3d round 2): V9 dropped, V8 kept

On PILOT 101–150, V9 left the airway read unchanged (an OTHER item in 49 of 50 reads), and the
heart and pleura reads failed whole on the yes/no list's type (not assessed in 46 and 42 of 50
studies; V8: 0 and 1). The lung reads matched V8. **V9 is dropped**, and kept in the repository
as a record, as V4 is. V8 stays the round 2 set for the check on the reserved POOL studies
(researcher decision 2026-11-24).

### Amendment 2026-11-25 (M3): the template set is frozen

Spec v0.8 §9.4, §14 M3; researcher decision 2026-11-24 (M3-48): arm D's set is V8 on the draft
set templates-v0.1, with the OTHER names-no-finding rule in the parser.

- **The pin.** `config/templates/frozen.yaml` records the set (`region_v8.yaml`), its ID and its
  SHA-256 (over both files, the base's first), the hash the M3 acceptance run recorded. The set
  files keep their bytes, `status: draft` lines included, so that hash stays valid; the pin is
  what freezes them. A change to either file is a new set and a new pin.
- **Use.** `scripts/run_pilot.py` runs the frozen set by default, refuses it if its hash is not
  the pin's, and records `templates_frozen` in its manifests (decision 0018 amendment
  2026-11-25).
- Not covered: arm B's templates, built and tuned at M4 (spec §14).

**Tests:** `tests/integration/test_template_library.py` (the pinned hash),
`tests/integration/test_run_pilot.py`.
