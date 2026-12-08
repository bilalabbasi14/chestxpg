// The live page's scripted scenarios and the demo case each one replays
// (decision 0013 amendments 2026-12-08, 2026-12-09).
import type { DemoCaseImages } from "./types";

export const SCENARIOS = [
  { id: "normal", label: "Normal chest X-ray", caseId: "normal" },
  {
    id: "effusion",
    label: "Left pleural effusion (indeterminate)",
    caseId: "effusion-left-indeterminate",
  },
  {
    id: "pneumothorax",
    label: "Pneumothorax (side unspecified)",
    caseId: "pneumothorax-side-unspecified",
  },
  {
    id: "consolidation",
    label: "Right consolidation (indeterminate)",
    caseId: "consolidation-right-indeterminate",
  },
  { id: "cardiomegaly", label: "Cardiomegaly (probable)", caseId: "cardiomegaly-probable" },
  {
    id: "multiple",
    label: "Multiple findings (every sentence form)",
    caseId: "multiple-findings",
  },
] as const;

/** The demo case image and crops a scripted scenario shows, or null for an unknown one. */
export function scenarioImages(scenarioId: string): DemoCaseImages | null {
  const scenario = SCENARIOS.find((s) => s.id === scenarioId);
  if (scenario === undefined) return null;
  const base = `/demo/cases/${scenario.caseId}`;
  return {
    full: `${base}/full.jpg`,
    crop_left: `${base}/crop_left.jpg`,
    crop_right: `${base}/crop_right.jpg`,
  };
}
