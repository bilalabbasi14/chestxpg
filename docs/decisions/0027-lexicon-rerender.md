# 0027 — Re-rendering arm D's reports with the second lexicon

- **Date:** 2026-11-30
- **Status:** final
- **Spec:** v0.8 §4.5, §11.6 item 10; V7-11; pre-registration A-0 v1.0 §7.6

## Context
The lexicon-swap sensitivity re-renders D's TEST reports from the logged evidence with the
second lexicon, through the same renderer, so only wording changes. The spec does not say how
the final check's repairs (removed unsupported negatives, added limitation sentences) are
carried over.

## Decision
- **`scripts/rerender_reports.py`** renders the renderer's plan from each study's final state
  twice, with the vocabulary's lexicon and with the second, and pairs the two plans sentence by
  sentence (same kind, cited entries and region). Each sentence of the logged final report is
  replaced by its pair; a limitation sentence the final check added is kept (the lexicon does
  not word it). The final check's removals therefore carry over unchanged.
- **Identity check:** the same procedure with the vocabulary's own lexicon must give back every
  logged final report exactly; if one study does not, nothing is written.
- Several run directories (a TEST run and its continuations, decision 0025) are joined into one
  report file, labelled arm D, whose header names the lexicon file and its SHA-256. It is the
  `--generated` input of the scorer; the scored file goes to `scripts/analyse_test.py
  --swap-scores` together with B's scores.

## Consequences
- No model call; the re-rendering can be run any time after D's TEST run, and scored with the
  same evaluators.
