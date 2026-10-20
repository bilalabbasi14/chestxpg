// A synthetic §5.2 rerun built from a real demo study, for the attempt selector: the demo
// run has no rerun. Attempt 1 stops after `cut` node steps (no study_end); attempt 2 is the
// whole study. Records, calls and decisions are relabelled; nothing else changes.
import type { StepView, StudySteps } from "../study/types";

function withAttempt(view: StepView, attempt: number): StepView {
  return {
    ...view,
    record: { ...view.record, attempt },
    calls: view.calls.map((c) => ({ ...c, attempt })),
    decisions: view.decisions.map((d) => ({ ...d, attempt })),
  };
}

export function withRerun(source: StudySteps, cut = 8): StudySteps {
  const first = source.steps
    .filter((v) => v.record.kind !== "study_end")
    .filter((v) => v.record.kind === "study_start" || v.record.step < cut)
    .map((v) => withAttempt(v, 1));
  const second = source.steps.map((v) => withAttempt(v, 2));
  return { ...source, final_attempt: 2, steps: [...first, ...second] };
}
