import { describe, expect, it } from "vitest";

import { SCENARIOS, scenarioImages } from "./liveScenarios";

describe("live scenarios", () => {
  it("shows each scripted scenario's demo case image and crops", () => {
    expect(scenarioImages("effusion")).toEqual({
      full: "/demo/cases/effusion-left-indeterminate/full.jpg",
      crop_left: "/demo/cases/effusion-left-indeterminate/crop_left.jpg",
      crop_right: "/demo/cases/effusion-left-indeterminate/crop_right.jpg",
    });
  });

  it("maps every scenario to a distinct demo case", () => {
    const cases = SCENARIOS.map((s) => s.caseId);
    expect(new Set(cases).size).toBe(SCENARIOS.length);
    expect(cases).toEqual([
      "normal",
      "effusion-left-indeterminate",
      "pneumothorax-side-unspecified",
      "consolidation-right-indeterminate",
      "cardiomegaly-probable",
      "multiple-findings",
    ]);
  });

  it("has no image for an unknown scenario", () => {
    expect(scenarioImages("unknown")).toBeNull();
  });
});
