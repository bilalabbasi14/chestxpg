# 0017 — Prompt template library v0.1 (draft)

- **Date:** 2026-11-10
- **Status:** draft. The wording is tuned on PILOT only, then frozen before any experiment
  (spec v0.7 §3.2, §9.4).
- **Spec:** v0.7 §2, §3.2, §4.3, §4.5, §5.1–5.5, §9.1, §9.2, §9.4, §12.3; prompt template
  design v0.1 (open decisions T2–T4 adopted)

## Context
The prompt template design v0.1 fixes each template's purpose, wording, inputs and
prohibitions. Its rules G1–G9 apply to every template (neutral wording, no study-specific
content, independent reads, the patient's side, a closed vocabulary, JSON only, one wording
across variants, one manifest for arm D and every evolved graph, English only). The
implementation does four things:
- maps each `{{placeholder}}` to the fields a request gives;
- injects the schemas the code generates, never hand-written schema text;
- keeps the text in template files referenced by ID (hard rule 3);
- tests the design's checklist (§14).

Where the design and the code disagreed, each disagreement was reported with options and
settled by the researcher on 2026-11-10; all are listed below, as are four found while
implementing.

**Adopted:**
- T2: the writer receives the planned sentences and chooses their order only.
- T3: the writer's section order is the seed's region order, fixed in the template.
- T4: the verifier variants share one text, as do the final-check variants.

**Open:**
- T1: the quality value lists.
- T5: arm B's tool descriptions.
- T6: the guidance wording against PG App. B.5.

## Decision

### Files
| File | What |
|---|---|
| `config/templates/templates_v0.1.yaml` | The draft set: id `templates-v0.1`, status `draft` |
| `config/templates/smoke_placeholder.yaml` | The placeholder set in the new format (`smoke-placeholder-v1`); still refused outside smoke runs (decision 0016) |
| `graphs/arm_templates.txt` | Arm template manifest: `arm_a_findings_v1`; arm B's four IDs marked `provisional` |
| `graphs/templates.txt` | Unchanged IDs; `second_read_v1` noted as a tool |
| `src/chestxpg/models/templates.py` | The template-set format |
| `src/chestxpg/models/fields.py` | The placeholder mapping |
| `src/chestxpg/models/parsing.py` | The controller's reply schema |
| `src/chestxpg/executor/runners/` | The quality, writer, verifier and final-check reply schemas |
| `src/chestxpg/vocab/` | `region_display`, `region_scope`, `allowed_zones` |
| `src/chestxpg/validation/` | `load_arm_template_ids`; the region schema ID convention, exported |

### The template-set format
- **Parts:** a template is a string (the user part alone) or a `system` and a `user` part. The
  engine sends the system part as the system message.
- **Fragments:** `{@name}` inserts a fragment when the set loads; a fragment never inserts
  another. The field builders also render fragments: line formats (`concept_line`,
  `yes_no_question`, `region_heading`, `region_line`, `hop_heading`, `numbered_sentence`),
  fixed texts (`no_transitions`, `no_advice`, `proceed_action`), the quality note and the
  stricter-retry block. No prompt text is in `src/`.
- **Patterns:** a key may hold several `*` wildcards; the exact ID wins, then the longest
  matching pattern. A stricter retry `<id>:strict` uses its own key or a pattern ending in
  `:strict`. Without one, it is its base template with the `strict_retry` fragment before the
  user part (design §2.4); the previous reply is not shown.
- **Tools:** `second_read_v1: classifier`. The classifier is not a prompted model; asking for
  its prompt is an error (design §10). Its configuration (model, label table, thresholds;
  spec §20 #39) is the run's.
- **Parameters:** `report_region_order` is the seed's region order (decision 0012 D1). It is
  a template parameter, not a graph parameter, so an evolved region order (E4) leaves the
  report's order unchanged.
- **Rendering:** a field is built only when the template uses it, and a field the request
  cannot give is an error. An empty optional block leaves one paragraph break, and each part
  is stripped.
- **Hash:** the template hash in `CallMeta.template_hash` is the SHA-256 of the JSON of both
  parts.

### Placeholder mapping
Study content comes from the request alone. Fixed vocabulary text is looked up by the IDs
the request carries (item 5).

| Design placeholder | Field | Built from |
|---|---|---|
| `{{region_display}}` | `region_display` | The one covered region (from `output_schema_id`), by its display name |
| `{{region_displays}}` | `region_displays` | The covered regions' display names |
| (item a) | `region_id` | The one covered region's ID |
| `{{region_scope}}` | `region_scope` | Each covered region's `scope`, then its `scope_extensions` items, each once |
| F-QUALITY-NOTE "if flagged" | `quality_note` | The `quality_note` fragment naming the flagged regions among those covered; empty otherwise |
| `{{finding_concepts}}` | `finding_concepts` | The request's finding concepts per covered region, `concept_line` each, without OTHER (the template explains it); a `region_heading` per region when merged |
| `{{yes_no_questions}}` | `yes_no_questions` | The request's yes/no concepts per covered region, `yes_no_question` each; headings when merged |
| `{{allowed_sides}}` | `allowed_sides` | Every side the covered regions' findings branches allow (listed concepts and OTHER), in `Side` order |
| `{{allowed_zones}}` | `allowed_zones` | The listed concepts' zones, in `Zone` order |
| "at most 8 words" | `other_max_tokens` | OTHER's `max_tokens` in the vocabulary (8) |
| `{{crop_side}}` | `crop_side` | The request's crop, as the patient's side |
| `{{output_schema}}` | `output_schema` | The request's generated schema, as JSON |
| `{{region_list}}` | `region_list` | `region_line` for every vocabulary region |
| `{{concept_id}}`, `{{concept_display}}` | `concept_id`, `concept_display` | A targeted read's one concept and its display name |
| `{{allowed_sides}}` (PROBE) | `concept_sides` | Every side the regions that ask the concept allow |
| `{{planned_sentences}}` | `planned_sentences` | `plan_report`'s sentences as a JSON list of `{"region"?, "sentence"}`: a limitation's own region; for a finding, the first region in `report_region_order` among its cited entries' regions; none for a negative |
| `{{region_order_displays}}` | `region_order_displays` | `report_region_order`, `region_line` each (ID with display name) |
| `{{evidence_table}}` | `evidence_table` | One JSON object per entry: ID, concept, display name (OTHER: its text), assertion, side, region, support (source, agrees) |
| `{{numbered_sentences}}` | `numbered_sentences` | The report's sentences, `numbered_sentence` from 1 |
| `{{current_node}}` | `current_node` | `GuidanceContext.current_node` (item 6) |
| `{{subgraph_text}}` | `subgraph_text` | `subgraph_hops`: per hop a `hop_heading`, then its lines, or `no_transitions` |
| `{{state_summary}}` | `state_summary` | The `StateSummary`, as JSON |
| `{{recent_steps}}` | `recent_steps` | The last three path steps, as JSON without call IDs |
| `{{tool_descriptions}}` | `tool_descriptions` | Arm B's (provisional) |
| `{{advice}}` | `advice` | The advice as given; `no_advice` when empty |
| `{{admissible_actions}}` | `admissible_actions` | The admissible IDs, one per line; proceed as `proceed_action` (item 7) |
| `{{calls_available}}` | `calls_available` | `ControllerContext.calls_remaining`: the calls not held for guaranteed steps, after this decision's own (CC-6) |

Arm A's template has no field: it sees the image and its text only.

### Disagreements and how they were settled
| # | The design | The code | Settled |
|---|---|---|---|
| 1 | Yes/no answers give `assertion` | The schema's field is `answer`; an item with `assertion` is dropped | The template says `answer` |
| 2 | Quality reply `affected_regions`, with value lists | `flags`, free strings, no region list in the request | Reply field `affected_regions` (state keeps `Quality.flags`); the value lists as enums, `DRAFT(spec§3.2)` while T1 is open; values off the list still stored; the region enum from the vocabulary |
| 3 (i) | The writer gets the planned sentences (T2) | It got raw entries | `TextLLMRequest.planned_sentences`, filled from `plan_report`; `evidence` kept, unused by the template |
| 3 (ii) | Findings grouped by region | A planned finding sentence has no region (only limitations may) | The prompt lists each finding with the first region, in the fixed order, of the entries it cites |
| 3 (iii) | The writer schema is injected | None is generated; the request had no schema field | `WRITER_SCHEMA` generated from `ReportSentence`; `TextLLMRequest.output_schema` |
| 3 (iv) | `{{region_order_displays}}` (T3) | — | `report_region_order` in the template file, rendered with display names |
| 4 | Final check `{"contradiction", "sentence_indices", "reason"}` | Read a list `contradictions` | The parser reads the design's shape; only a true or false `contradiction` parses |
| 5 | Display names, scope, sides, zones | The requests carry IDs only; decision 0016 A7: fields from the request alone | The backends get the vocabulary and look up fixed text by the request's IDs (A7 amended); scope = `scope` + `scope_extensions`, adopted pending clinical sign-off (spec §3.2 writes both into the region template); sides and zones listed per region, combined; the schema keeps each concept's own, so an item with a side its concept does not allow is dropped |
| 6 | `{{current_node}}` | Not in `GuidanceContext`; not on the path until DECIDE ends | `GuidanceContext.current_node`, set by the executor |
| 7 | Actions as `<id>: <short description>` | Nodes carry only an ID and a type | IDs only, plus one fixed description: "proceed: continue to the next step without an optional check" |
| 8 | Rendered text passes the B8 linter | B8 was written for edge text: counts, the injected schema and concept lists followed by "Reply with JSON" fail it | Each template's wording is linted, placeholders removed, line by line; rendered prompts are checked for blocked terms. "8 words" is the vocabulary's limit; "3 sentences" is "three sentences" |
| 9 | Inline JSON shapes in the controller, verifier and final-check text | No schema was generated for them | Generated next to their parsers and injected; the wording says "Reply with JSON matching this schema" |
| 10 | `arm_a_findings_v1` | `single_pass:findings_v1` | Renamed to `arm_a_findings_v1` (only smoke runs used the old ID) |
| 11 | Arm IDs in the template manifest or a separate arm manifest | — | A separate `graphs/arm_templates.txt`; B7 reads only `graphs/templates.txt`, so no graph node can name an arm's template |
| 12 | The final check sees no evidence | Its request carries the evidence | Request unchanged; the template does not use it |
| 13 | — | The smoke script defaults to the placeholder set | Default unchanged; `--templates config/templates/templates_v0.1.yaml` runs the draft set (`DRAFT_TEMPLATES`) |
| a | Only the merged variant names each item's region | The parser drops an item without `region`, single region or not | The single-region and crop variants give `- region: "<id>"` for findings and "give region" for questions |
| b | The crop variant is §2.1 with the crop paragraph, so it keeps the "use n/a" line | On a crop a listed concept takes only the crop's side | The crop variant drops that line |
| c | "Part 1", "Part 2" and the writer's "1. 2. 3." | B8's numeric-prior rule fires on them | The wording lint exempts structural numbering only ("Part <n>", a list marker at a line's start) |
| d | Guidance system: "…whether any finding is present or absent" | B8 blocks "is present" | Reworded: "Never state or speculate on the presence or absence of any finding." |

**Wording adapted in other places, all following the items above:**
- **Merged variant:** "this region" becomes "these regions" or per region, as §2.2 lists by
  region.
- **Writer:** one clause, "each finding is listed with the region of its entries" (3 (ii)).
- **Structured replies:** the controller's, verifier's and final-check's request their reply
  "matching this schema" with the same hints the inline shapes gave (9).
- **No code text in prompts:** the reply models carry no docstrings, because pydantic would
  copy them into the injected schema.

### What the tests cover (design §14)
| Checklist item | Tests |
|---|---|
| 1. Arm A and arm B IDs; which manifest | `tests/unit/validation/test_templates.py` |
| 2. Placeholder mapping | `tests/unit/models/test_fields.py` |
| 3. Generated schemas injected | `tests/unit/executor/runners/` (quality, writer, verifier, final check), `test_fields.py` (controller), `tests/integration/test_template_library.py` (every prompt's schema; no description) |
| 4a. Every manifest ID has a template and every template an ID | `test_template_library.py` |
| 4b. Every template renders for every region, concept and crop it applies to, on the real vocabulary | `test_template_library.py`, through the real runners (strict retries, both crops of every zoom) |
| 4c. B8 and blocked terms | `test_template_library.py` |
| 4d. G7: variants identical apart from the ID | `test_template_library.py` |
| 4e. G3: no read sees another's answer | `test_template_library.py`: every read on a state that holds answers, and the seed graph end to end |
| 4f. Example outputs parse through the real parsers | `test_template_library.py`: synthetic replies valid against the injected schemas, every role, end to end |
| 5. Disagreements | This record |
| 6. Placeholder set refused outside smoke runs | `tests/unit/models/test_templates.py` |

### DRAFT markers that remain (removed only after PILOT tuning)
- `DRAFT(spec§3.2)`: the quality value lists (T1): `executor/runners/_quality.py`, the template
  file, `state/models.py`.
- `DRAFT(spec§4.3)`: `guidance_v1` is our wording after PG's guidance structure; compare it
  with PG App. B.5 before freezing (T6). In the template file.
- `DRAFT(spec§20#27)`: arm B's wording, tool descriptions included, is not written (T5); its
  IDs are provisional.
- `DRAFT(spec§20#26)`: the advice cap the guidance wording assumes.
- Earlier markers, unchanged:
  - the `region_findings_v2` shape (`vocab/_generate.py`);
  - `targeted_answer_v2` (`executor/runners/_reads.py`);
  - the writer schema ID (`_writer.py`);
  - the template and schema IDs (`executor/runners/_config.py`).

## Alternatives considered
- **Display names in the request types:** rejected for item 5 in favour of vocabulary lookups.
  It would change the backends' and executor's interfaces and every input hash for text that
  never varies by study.
- **Arm IDs in `graphs/templates.txt`:** rejected (item 11). B7 would let a graph node name
  them.
- **A fixed, hand-written schema in each template:** rejected (rule of the design §0; item 9).
  Generated schemas cannot drift from their parsers.

## Consequences
- **Input hashes change:** the requests of the quality check, the guidance, the writer, the
  verifier and the final check gained fields, so their input hashes changed. The web app
  fixtures are regenerated. Older run logs still load.
- **Interfaces:** all changes are additive, except `build_backends`, `ModelVLM` and
  `ModelTextLLM`, which now take the vocabulary.
  - Request types: `GuidanceContext.current_node` (required); `TextLLMRequest.planned_sentences`
    and `output_schema`.
  - Vocabulary: `region_display`, `region_scope`, `allowed_zones`.
  - Validation: `load_arm_template_ids` and two schema-ID constants.
  - Executor: `PROCEED` and `STRICT_SUFFIX` exported.
  - Engine: `generate(..., system=...)`.
- **The template set:** for PILOT tuning (design §15). The targets are fewer than 5 % parse
  failures per template after one retry, a parsable "Suggested action" line in at least 95 %
  of guidance calls, and under 5 % finding-asserting advice.
- **Still to tune:**
  - Region reads that ask no yes/no question (airway and mediastinum, bones and soft tissue,
    devices) render Part 2 with an empty list.
  - The combined side listing offers values some concepts do not take (item 5).
- **Entry IDs in prompts:** writer and verifier prompts show entry IDs, which begin with the
  hashed study ID. The requests carry them and traceability needs them. No read's prompt
  shows one (tested).

## Amendments

### 2026-11-10 — Entry-ID aliases, Part 2 left out, fragments in the hash
**Requested by the researcher:**
- **Entry-ID aliases (G2):**
  - **The problem:** entry IDs begin with the hashed study ID.
  - **What the prompts show:** the writer's planned sentences and the verifier's evidence
    table show per-prompt aliases instead: `e1`, `e2`, … in the order the prompt first shows
    the entries.
  - **Reading the reply back:** the text-LLM backend reads every `entry_ids` list in the
    reply back to the real IDs before the executor parses it. A value the prompt did not show
    is left as written and matches no entry. The verifier then ignores it, and a writer
    sentence citing it fails traceability, as an unknown entry ID does.
  - **What the logs show:** the raw reply is logged as the model wrote it, with aliases; the
    parsed reply carries the real IDs.
  - **Recomputing:** a call's aliases follow from its request and template, so they can be
    recomputed.
  - **Result:** no prompt shows an entry, call or study ID, and no rendered prompt holds a
    64-hex string (tested with a hashed study ID). This replaces "Entry IDs in prompts"
    under Consequences.
- **Part 2 left out:**
  - **When:** a region read whose covered regions ask no yes/no question (airway and
    mediastinum, bones and soft tissue, devices) has no Part 2.
  - **How:** the block is a fragment, `yes_no_part` (`yes_no_part_merged` for a merged read),
    rendered only when a question is asked.
  - **The schema is unchanged:** it still requires `yes_no` as an empty list. A reply
    without the list is unparsable, as before, and the prompt no longer mentions the list,
    so watch this on PILOT.
  - **Result:** this replaces the first "Still to tune" item.
- **Mapping:** `planned_sentences` and `evidence_table` show aliases. `yes_no_part` is a new
  field; the three region templates use it in place of Part 2's text.

**Corrected while making these changes:** the builders render the set's fragments into
prompts (line formats, the quality note, Part 2). A fragment change therefore changed the
prompt but not the logged template hash. A template's hash now covers its two parts and every
fragment of the set, so a changed fragment changes every template's hash. This corrects
"Hash" under the template-set format above.

**Tests:** `tests/unit/models/test_fields.py`, `test_backends.py`, `test_templates.py`,
`tests/integration/test_template_library.py`.

### 2026-11-12 — Fixes after the first smoke test (researcher decision)
**The run:**
- **Setup:** Kaggle, two T4 GPUs (driver 580); torch 2.9.1 (CUDA 12.8 build); Qwen2.5-VL-7B-Instruct
  at the pinned revision, in float16, spread over both cards (`device: auto`); this draft set.
- **Data:** one public NIH chest radiograph.
- **Numbers:**
  - Arm D: 13 calls, 15.7 seconds per call on average (median 14.1, max 33.4).
  - Arm A: one call of 16.6 seconds.
  - Peak GPU memory: 20.3 GiB across both cards.
- **Warnings:** the tokenizer's "incorrect regex pattern" warning did not appear.

**What failed and why:**
- **Region reads:** all six reads of the three regions that ask no yes/no question failed,
  first calls and strict retries alike. With Part 2 left out, no reply included the
  `yes_no` list, and a reply without it counted as unparsable. The three regions were
  marked not assessed.
- **The writer:** its reply copied each finding's listed region into the sentence. A region
  is allowed only on a limitation sentence, so the whole reply was refused and the code
  template wrote the report. The injected writer schema allowed `region` on every
  sentence. The reply also echoed the schema's `$defs` block.
- **Strict retry:** for bones and soft tissue, the first call found nothing and the strict
  retry found a fracture.

**Settled:**
1. **A missing yes/no list:** when no covered region asks a yes/no question, a missing
   `"yes_no"` counts as an empty list. When one does, a missing list is still an error, and
   a value that is not a list is unparsable either way. The schema is unchanged. This
   replaces the PILOT watch item of the amendment of 2026-11-10.
2. **The writer:**
   - **Parsing:** a `region` on a finding or negative sentence is ignored before
     validation.
   - **Schema:** it is generated from `ReportSentence` in two branches. A finding or
     negative has no region; a limitation must have one.
3. **Flat schemas:** every injected schema generated from a reply model is flat, with no
   `$defs` and no `$ref`. Local references are replaced by their definitions
   (`flat_schema`). This covers the writer and verifier schemas, which had them, and the
   final check's. The controller's and the vocabulary's schemas have none, as tested.
4. **The strict retry block:** it ends with "If you see no abnormalities, an empty findings
   list is a valid answer." (G1: the retry must not push the model towards reporting
   something.)

**Still open:**
- **Image processor:** the loader asks for the slow image processor (`use_fast=False`), but
  transformers warned that the fast one is now the default. Which one actually ran is not
  yet checked.

**Tests:**
- `tests/unit/executor/runners/test_assess.py`, `test_writer.py`, `test_verify.py`,
  `test_final.py`
- `tests/unit/models/test_fields.py`
- `tests/integration/test_template_library.py`

### 2026-11-13 — Decisions on the smoke-test findings (researcher decision)
**The runs:** the 2026-11-12 fixes, on eight public NIH chest radiographs (the eight-image
run after the session restarted), and arm D on one blank grey image. Same setup as the
2026-11-12 amendment.

**1. Sides and zones per concept.** This replaces "sides and zones listed per region,
combined" in item 5.
- **The problem:** the combined listing offered values some concepts do not take, and the
  schema dropped the items that used them. The eight-image run lost 17 findings this way:
  - 13 pleural effusions given the zone `upper` or `lower`, which the listing offered for
    pneumothorax;
  - 4 enlarged cardiomediastinal silhouettes given the side `midline`, which the listing
    offered for OTHER.
- **Now:** each concept's line gives its own sides and zones (`concept_line` with `{sides}`
  and `{zones}`). OTHER's line gives its sides (`other_line`, a new fragment), as OTHER has
  no zone and the template still explains it apart. A merged read lists each region's
  values under its heading, and a crop read gives the crop's side.
- **The wording:**
  - The side line: one of the sides listed with its concept; "n/a" only where it is
    listed.
  - The zone line: one of the zones listed with its concept. Every concept's zones include
    "n/a", as tested.
- **The schema is unchanged:** it still enforces each concept's own lists. For OTHER, whose
  side is optional, "n/a" is read as no side, as before.
- **Mapping:**
  - `{{allowed_sides}}` and `{{allowed_zones}}` are now part of the `finding_concepts`
    lines.
  - The `allowed_sides` and `allowed_zones` fields are removed.
  - The placeholder set gains `other_line: "OTHER"`, its concept line unchanged.
- **Other effects:**
  - The fragments changed, so every template's hash changed.
  - This replaces the second "Still to tune" item.

**2. Image processor.** This replaces "Still open" of the 2026-11-12 amendment.
- **What ran:** the PIL processor, `Qwen2VLImageProcessor`. This was checked locally with
  the locked transformers 4.57.6 and Qwen2.5-VL's processor files, not on Kaggle.
  - The loader gets `Qwen2VLImageProcessor`, and the processor holds that object with the
    fast tokenizer.
  - The warning comes from a default fast image processor that `AutoProcessor` builds while
    loading and then discards.
  - `use_fast=False` on the processor itself would also give the slow tokenizer, so the
    image processor is still loaded on its own.
- **Chosen:** for each vision family, the PIL class its checkpoints were saved with
  (`IMAGE_PROCESSORS`): `Qwen2VLImageProcessor` for Qwen2.5-VL, `Gemma3ImageProcessor` for
  MedGemma. Why:
  - The smoke runs and the watch items below were made with it.
  - It runs on the CPU, so preparing an image does not depend on the device or the
    torchvision version. transformers says the fast class "may produce slightly different
    outputs".
  - It is the class the checkpoint names.
- **Rejected:** the fast (torchvision) class. Its gain is speed, and preparing an image
  takes little time next to 7–15 seconds of generation per call.
- **Every run uses the same one:**
  - The engine refuses any other class (`BackendUnavailable`, naming both classes) and
    checks that the processor holds the one it loaded.
  - The settings come from the pinned revision.
  - The run manifest records `models.vlm.image_processor` as `{"class", "settings"}`.
  - The smoke script prints the class.

**3. PILOT watch items.** These are smoke-test observations on eight public images, not
results. No wording is changed on them: the wording is tuned on PILOT counts only (§9.4).
They set what PILOT tuning checks first.

| Watch item | Smoke test |
|---|---|
| Present-bias in region reads | Cardiomegaly present on 8 of 8; consolidation "present" in the yes/no answers on 8 of 8, both sides; enlarged cardiomediastinal silhouette on 8 of 8; pleural effusion indeterminate, bilateral, on 8 of 8. Arm A (the same model, free text) called the same images normal apart from devices |
| Blank image | On one blank grey image, arm D gave negatives only ("No cardiomegaly. No consolidation. No pneumothorax. No pleural effusion."): the reads respond to the image |
| Zooms | 20 of 20 indeterminate |
| Writer-added negatives | 36 sentences the writer added, removed by the final check (`unsupported_negative`), over 8 studies |
| Forced templates | 3 reports fell back to the code template after regeneration |
| Contradiction flags | 5 not resolved |
| Duplicate device sentences | "Support device is present." twice when there is a device on each side: the vocabulary's device sentence has no side |
| Writer order | The writer did not follow the region order it was given |
| Timing | About 3.5 minutes per study for arm D and 15 seconds for arm A, on two T4 GPUs in float16; peak GPU memory 20.3 GiB |

**4. NIH label check:** `scripts/compare_smoke_labels.py`.
- **What it does:** a one-off check that prints the eight images' public NIH labels next to:
  - arm D's reads (concepts asserted present);
  - arm D's report (concepts its finding sentences cite);
  - arm A's text (the vocabulary's terms outside negated sentences, a keyword match).

  It then counts each concept. NIH labels are mapped to concepts for this check only
  (`NIH_TO_CONCEPT`); a label without a concept is listed, not counted.
- **Limits:** it reads public data only, writes nothing and changes no prompt. Its output is
  not a result and is not used to tune.

**Pending, not changed: the writer.** A design decision on removing the writer's LLM call is
pending. Under T2 and T3 the writer only orders the planned sentences, in a fixed order. Its
wording, and the writer items above, wait for that decision.

**Tests:**
- `tests/unit/models/test_fields.py`, `test_backends.py`, `test_config.py`,
  `test_engine.py`, `test_build.py`
- `tests/integration/test_template_library.py`, `test_smoke_models.py`,
  `test_compare_smoke_labels.py`
- `tests/integration/test_real_models.py` (marked `gpu`)

### 2026-11-13 — The writer template retired (spec v0.7.3 W-1)
**This decides the item left pending on 2026-11-13:** GENERATE_REPORT renders the report in
code (decision 0010 amendment 2026-11-13).
- **Removed (B2.35):**
  - `report_writer_v1`, from both sets and from the manifest;
  - `final_check:F2` and `final_check:F4`. The final check's key is now the exact
    `final_check:F1`, not the pattern `final_check:*`, with the same text, so its hash is
    unchanged.
- **G7 and T4:** G7 is moot for the final check; T4 still holds for the verifier.
- **T2 and T3 superseded** by spec v0.7.3 §2.1: the section order is code (decision 0010
  amendment 2026-11-13).
- **Mapping:**
  - The fields `planned_sentences` and `region_order_displays` are removed.
  - The template-set key `parameters`, whose only use was `report_region_order`, is removed.
    A set that still has it is refused, and the message says why.
- **Entry aliases** stay, for the verifier's evidence table.
- **Disagreements:** items 3 (i)–(iv) are moot.
- **The PILOT watch items of 2026-11-13:**
  - Writer-added negatives, forced templates and the writer's order no longer apply.
  - The unresolved contradiction flags come from the LLM review, which is unchanged.
  - Spec v0.7.3 asks for the Kaggle smoke test to be rerun, to confirm that the writer
    failures are gone and the call count fell.

**Tests:** `tests/integration/test_template_library.py`, `tests/unit/models/test_templates.py`,
`test_fields.py`, `tests/unit/validation/test_templates.py`.

### 2026-11-19 — The final check's template retired (researcher decision)
FINAL_CHECK makes no model call. Removed:
- `final_check:F1`, from both template sets and from the template manifest;
- the `numbered_sentence` fragment and the `numbered_sentences` field, which only it used.

The template sets' hashes change. The PILOT watch item "contradiction flags", 5 unresolved
in the smoke test, came from this review and no longer applies.

**Tests:** `tests/integration/test_template_library.py`, `tests/unit/validation/test_templates.py`.

### 2026-11-20 — `quality_v1` asks a reason for each affected region (researcher decision)
The reply's `affected_regions` lists `{"region", "reason"}` objects (decision 0010,
amendment 2026-11-20). Item 2's reply field keeps its name; its items change.
- **The draft set's wording** replaces "the regions below whose assessment is limited by
  image quality, artefact or positioning. Use [] if none." with one entry
  `{"region": "<region ID>", "reason": "<reason>"}` per region whose assessment image quality
  limits, and these reasons:
  - `"cut_off"`: part of the region is outside the image;
  - `"overlying_object"`: an object lies over the region and hides it;
  - `"rotation"`: rotation distorts the region;
  - `"exposure"`: the region is too dark or too bright to assess;
  - `"motion"`: the region is blurred by motion.

  It ends "Name a region only for one of these reasons. Use [] if none."
- **The reasons are listed in the schema's order.** A test checks the two against each other,
  as it does for the four quality fields.
- **The placeholder set** asks for the same objects, the reason from the schema.
- **Hashes:** `quality_v1`'s hash changes in both sets and in the region-read variants, which
  extend the draft set.
- **Still draft** (`DRAFT(spec§3.2)`, T1): the reasons and their wording are chosen on PILOT
  data like the rest.

**Tests:** `tests/integration/test_template_library.py`:
- the wording lists the schema's reasons;
- the synthetic quality reply flags a region with a reason and is valid against the injected
  schema.

### 2026-11-23 — The verifier's template retired (researcher decision)
VERIFY_EVIDENCE makes no model call (decision 0010, amendment 2026-11-23), so `verifier:*` is
removed from `templates_v0.1.yaml` and `smoke_placeholder.yaml`, and `verifier:V1`–`V3` from the
manifest `graphs/templates.txt`. The region-read variants V1–V4 extend `templates_v0.1.yaml`
and never overrode `verifier:*`, so none of their prompts changes; their set hashes do change,
since a variant's hash covers the base file's bytes (decision 0020). The `evidence_table` field
builder stays with the text-model interface (decision 0010, amendment 2026-11-23).

**Tests:** `tests/integration/test_template_library.py`, `tests/unit/validation/test_templates.py`.

### Amendment 2026-11-25: arm B's templates

`DRAFT(spec§20#27)` is resolved: arm B's wording, tool descriptions included, is written in
`config/templates/arm_b_v1.yaml` before any arm-B result (decision 0021). Its five IDs
(`arm_b_draft_v1`, `arm_b_guidance_v1`, `arm_b_controller_v1`, `arm_b_zoom_v1`,
`arm_b_revise_v1`) are active in `graphs/arm_templates.txt`; the provisional marks are gone.
New fields: `{draft}`, `{tool_results}` (arm B's guidance, controller and revision), `{finding}`
(arm B's zoom).
