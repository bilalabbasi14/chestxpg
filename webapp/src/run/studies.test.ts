import { describe, expect, it } from "vitest";

import { RUN } from "../test-fixtures";
import { outcomeOverview, shortHash, stepRecordsText, studyPath } from "./studies";
import type { StudyOverview } from "./types";

function study(index = 0): StudyOverview {
  const found = RUN.studies.studies[index];
  if (found === undefined) throw new Error(`no fixture study ${String(index)}`);
  return found;
}

describe("study list rows", () => {
  it.fails("shortens a hash to its first 12 characters", () => {
    const hash = study().study_hash;

    expect(hash).toMatch(/^[0-9a-f]{64}$/);
    expect(shortHash(hash)).toBe(`${hash.slice(0, 12)}…`);
  });

  it.fails("links to the study page with encoded segments", () => {
    expect(studyPath("demo run", "ab")).toBe("/runs/demo%20run/studies/ab");
    expect(studyPath(RUN.run, study().study_hash)).toBe(
      `/runs/${RUN.run}/studies/${study().study_hash}`,
    );
  });

  it.fails("summarises the outcome, regions, failures and study_normal", () => {
    const normal = study(0);
    const text = outcomeOverview(normal);

    expect(text).toContain("ok");
    expect(text).toContain("7 assessed");
    expect(text).toContain("0 not assessed");
    expect(text).toContain("study_normal: true");
    expect(text).not.toContain("failures");

    const failed: StudyOverview = {
      ...normal,
      final_outcome: "error",
      failure_codes: ["system_fail", "system_fail"],
      study_normal: null,
    };
    expect(outcomeOverview(failed)).toContain("failures: system_fail ×2");
    expect(outcomeOverview(failed)).toContain("study_normal: not computed");
  });

  it.fails("says whether step records exist, with the attempts", () => {
    expect(stepRecordsText(study())).toBe("yes (1 attempt)");
    expect(stepRecordsText({ ...study(), attempts: 2 })).toBe("yes (2 attempts)");
    expect(stepRecordsText({ ...study(), attempts: null })).toBe("no");
  });
});
