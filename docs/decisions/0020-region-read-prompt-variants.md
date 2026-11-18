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
