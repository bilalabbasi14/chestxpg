# 0014 — M0 data pipeline for MIMIC-CXR

- **Date:** 2026-11-04
- **Status:** draft
- **Spec:** v0.7 §8.2–8.4, §8.3 (D11), §12.3, §12.4, §14 M0. MIMIC-CXR replaces IU X-Ray as the
  primary dataset by researcher decision of 2026-11-04; v0.7 §8 still describes IU X-Ray and
  will be updated in v0.8.

## Context
M0 needs the inclusion flow, hashed study IDs and hashed split manifests. v0.7 §8 fixes the
rules for IU X-Ray only, so this record adapts §8.2–8.4 to MIMIC-CXR and states what the code
assumes about the files.

**So far the pipeline has run only on synthetic data** written for its tests
(`tests/fixtures/mimic/`, `tests/fakes/mimic.py`), with invented text and with IDs outside the
real ranges. No format assumption below has been checked against a real file.

Sources for the formats: the PhysioNet pages of MIMIC-CXR-JPG 2.1.0
(https://physionet.org/content/mimic-cxr-jpg/2.1.0/) and MIMIC-CXR 2.1.0
(https://physionet.org/content/mimic-cxr/2.1.0/), read as public descriptions only.

## Decision
**Module.** `src/chestxpg/data/`, run by `scripts/prepare_data.py`. It imports `enums` and
`vocab`; nothing imports it yet. Standard-library `csv` and `gzip` only: no new dependency.

**The run.** `prepare(data_dir, out_dir, vocabulary, *, seed, pilot_size, confirm_size, strata)`.
Each step's removals are one row of the inclusion flow:

| Step | Removed |
|---|---|
| `start` | (all studies in the metadata file) |
| `no_frontal_image` | no image with `ViewPosition` exactly PA or AP |
| `no_official_split` | no row in the split file |
| `not_in_study_list` | no row in the study list |
| `report_missing` | no report file |
| `no_findings_section` | no Findings header |
| `combined_findings_header` | Findings only under a header combining them with other content |
| `findings_only_placeholders` | only de-identification tokens |
| `findings_too_short` | fewer than 3 words (empty included) |
| `no_strata_label` | the strata source has no label for the study |
| `subject_also_in_official_test` | a train or validate study of a subject also in the official test split |
| `extra_study_test_patient` | TEST keeps one study per patient |
| `extra_study_pilot_confirm_patient` | PILOT and CONFIRM keep one study per patient |

Starting count minus removals must equal the table's final count and the number of manifest
rows, or the run stops (`DataIntegrityError`).

**Findings** (`data/findings.py`). The section runs from the Findings header to the next header.
A header is, at the start of a line and followed by a colon: a listed name in any case, or any
phrase in capitals. A listed name in capitals also counts anywhere in a line; a listed name
counts alone on a line without a colon. The first Findings section is taken. Whitespace is
normalised, and a run of three or more underscores becomes one `___`; separate tokens stay
separate. The text is otherwise never changed.

**Strata** (`data/strata.py`). Abnormal if any of the 12 pathology labels is 1.0 or -1.0;
otherwise normal, including all blank. The labels are read from the vocabulary (hard rule 1):
every concept's CheXpert label except those of derived and device concepts, which leaves
Pneumonia in and No Finding and Support Devices out, as §8.3 lists them. These are **not** the
vocabulary's 12 `gate_labels`, which keep Support Devices and drop Pneumonia. `StrataSource` is
a protocol (`name`, `stratum(study_id)`), so CheXbert labels can replace the file.

**Splits** (`data/splits.py`), by patient:
- **TEST:** official `test` split only; one study per patient; a seeded ordered list in which
  every prefix is within one study of each stratum's share, so TEST n (set after P0) is its
  first n.
- **PILOT 150, CONFIRM 200:** train + validate; one study per patient; allocated by largest
  remainder over the strata of the patients' chosen studies. PILOT and PILOT + CONFIRM are
  allocated cumulatively, so a stratum is never over-drawn and PILOT does not depend on the
  CONFIRM size.
- **POOL:** the remaining patients with all their eligible studies. It is the remainder, so it
  is not stratified by selection.

Every seeded choice orders by a SHA-256 of (seed, purpose, ID), so the result depends only on
the seed and the IDs: not on input order, nor on Python's random generator. `--seed` is required
and has no default. Too few patients is an error: sizes are never reduced. `check_splits` asserts
patient disjointness, the source of TEST and one study per patient.

**Study hash** (`data/hashing.py`). The repository's convention, reused: the SHA-256 hex digest
of the study ID's UTF-8 bytes, as in the demo run and in the form the tracer requires (decision
0011). The ID hashed is `study_id` as written in the CSV files, without the path's `s` prefix.

**Outputs**, in a directory given on the command line. Existing outputs are never overwritten
(§12.4: a second run must not silently replace the split behind a hashed manifest). Bytes do not
depend on the run or the platform.

| File | Holds |
|---|---|
| `manifest_{pilot,confirm,test,pool}.csv` | position, study hash, subject, study and dicom IDs, image path, report path, stratum, official split |
| `inclusion_flow.csv` | step, reason, removed, remaining |
| `images_pilot_confirm_test.txt`, `images_pool.txt` | relative JPG paths, one per line (`wget -i <list> --base=<dataset root URL>`) |
| `manifest_metadata.json` | seed, sizes, input-file hashes, reports read and their digest, counts per split, output hashes, overlap count, strata source, vocabulary hash and version, dataset versions |

No output holds report text. The script prints only counts and file hashes, and input errors
name files, lines and columns, never a value. A report that cannot be read is named by its study
hash only.

**DRAFT markers introduced.**

| Marker | Location | Assumption |
|---|---|---|
| `spec§8.2` | `data/images.py` `FRONTAL_VIEWS` | frontal image choice: exactly PA or AP, PA first, then the lowest `dicom_id` (replaces §8.2 "first by file order") |
| `spec§8.3` | `data/findings.py` header lists | which names are Findings, combined and other section headers |
| `spec§8.3` | `data/strata.py` `CheXpertFileStrata` | CheXpert-file strata until CheXbert runs |
| `spec§8.4` | `data/splits.py` `_one_per_patient` | one study per patient in PILOT, CONFIRM and TEST, a seeded choice |

**Assumptions about the file formats.** Readers are strict: each of these, if false, stops the
run with a clear error unless noted.

| # | Assumption | Basis |
|---|---|---|
| F1 | `cxr-study-list.csv.gz` has columns `subject_id`, `study_id`, `path` | **Not documented** on the page, which only says it maps studies to patients |
| F2 | The metadata file has `subject_id` and `study_id` | The researcher's task states it; **the page's column list does not name them** |
| F3 | The split file has `dicom_id`, `study_id`, `subject_id`, `split` in {train, validate, test}, one row per image, and a study's rows agree | Columns and values documented; agreement within a study assumed |
| F4 | The CheXpert file has `subject_id`, `study_id` and the vocabulary's 14 labels, one row per study, with values written exactly `1.0`, `0.0`, `-1.0` or blank | Labels and values documented; the exact spelling (`1.0`, not `1`) and one row per study assumed |
| F5 | `ViewPosition` may be blank; a blank or any other value (`LATERAL`, `AP AXIAL`) is not frontal | Values documented by example; **the page does not say whether it can be blank** |
| F6 | Subject and study IDs are digits; a `dicom_id` holds only letters, digits and hyphens; `dicom_id` order is string order | Assumed; a `dicom_id` goes into a path |
| F7 | Reports are at `files/pXX/p<subject_id>/s<study_id>.txt`, XX the subject's first two digits, and the study list's `path` says so | Documented by example; the `path` value assumed |
| F8 | Images are at `files/pXX/p<subject_id>/s<study_id>/<dicom_id>.jpg` | Documented by example, and the stem as the `dicom_id` |
| F9 | Reports are UTF-8 | **Not documented** |
| F10 | De-identified text is `___` | Documented ("three consecutive underscores") |
| F11 | Reports have sections with headers as above | **Not documented**: the page calls a report a free-text note. Not an error if false: such a report is counted as having no Findings section |
| F12 | The data directory holds the four CSV files side by side and the reports under `files/` | Our layout. PhysioNet serves the two datasets as separate trees, so they must be arranged like this first |

**Choices the spec does not fix.** Made so that the pipeline can run; each is visible in the flow
table or the metadata, and each is open to review.

- A header combining Findings with other content (`FINDINGS AND IMPRESSION`) is excluded, not
  taken as Findings, because its reference would include the impression. It is counted apart from
  "no section", so the real count is known before deciding.
- A placeholder is not a word for the 3-word rule (`___ ___ clear.` has one word).
- A study with no CheXpert row is excluded: treating it as normal would be a guess.
- A study missing from another file is excluded and counted. A study that **disagrees** across
  files (two subjects) is an error.
- If a subject is in the official test split and in train or validate, their train or validate
  studies are removed and TEST keeps its studies, so that nothing can leak into TEST. The number
  of such subjects is in the metadata and printed.
- A patient's stratum for the PILOT and CONFIRM allocation is that of their chosen study.

**Not applied, as §8.2 asks to state.** "Adults only" and "English": the four input files have no
age or language field, so neither filter is applied.

**Not in this pipeline.** Image conversion (§8.3), the orientation check of 50 images and the
licence record (§14 M0): they need the real data. The vocabulary frequency audit (§8.3).

## Alternatives considered
- **The vocabulary's `gate_labels` for the strata** — the wrong 12 labels (above).
- **Python's `random`** — its results could change between versions and depend on input order.
- **A salted study hash** — left open below; no salt is the repository's only precedent.
- **Reducing PILOT or CONFIRM when patients are few, or keeping both sides of an overlap** — each
  would change the design silently.
- **`pandas`** — a new dependency, not needed for these files.

## Consequences
- **Before the first real run:** check F1–F9 on the real files. A false assumption stops the run
  with a clear error, without printing a value.
- **The unsalted hash can be reversed by anyone who has the IDs:** study IDs are 8 digits, so the
  hashes can be enumerated. It protects nothing against someone with dataset access. This matters
  if logs are released (§12.4). Whether to add a salt is open; adding one changes every
  `study_hash`, so it should be decided before the manifests are hashed for an experiment.
- **Manifests hold dataset IDs:** the output directory belongs outside the repository, and with
  access control (§13 item 4).
- **Spec v0.8** should cover: MIMIC-CXR as the primary dataset, the licence and access rules of
  §13 item 3 for it, the frontal rule, strata from the CheXpert file until CheXbert runs, and one
  study per patient.
- **When CheXbert runs:** pass a new `StrataSource`. The strata change, so the splits and
  manifests must be regenerated before any experiment.
- **PILOT reports:** review the header lists, and how many reports fall in the combined-header
  and no-section rows, before the markers are resolved.
