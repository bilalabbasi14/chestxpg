// Study list rows on the run page (design §3.3): hashed IDs only (decision 0011), an
// outcome overview from the API's study overview, and whether playback has step records.
import type { StudyOverview } from "./types";

export function shortHash(hash: string, length = 12): string {
  return hash.length > length ? `${hash.slice(0, length)}…` : hash;
}

export function studyPath(run: string, studyHash: string): string {
  return `/runs/${encodeURIComponent(run)}/studies/${encodeURIComponent(studyHash)}`;
}

function failureCounts(codes: readonly string[]): string {
  const counts = new Map<string, number>();
  for (const code of codes) counts.set(code, (counts.get(code) ?? 0) + 1);
  return [...counts]
    .map(([code, n]) => (n === 1 ? code : `${code} ×${String(n)}`))
    .join(", ");
}

export function outcomeOverview(study: StudyOverview): string {
  const parts = [
    study.final_outcome ?? "no path",
    `${String(study.regions_assessed)} assessed, ${String(study.regions_not_assessed)} not assessed`,
    `study_normal: ${study.study_normal ?? "not computed"}`,
  ];
  if (study.failure_codes.length > 0) {
    parts.push(`failures: ${failureCounts(study.failure_codes)}`);
  }
  return parts.join(" · ");
}

export function stepRecordsText(study: StudyOverview): string {
  if (study.attempts === null) {
    return "no";
  }
  return `yes (${String(study.attempts)} attempt${study.attempts === 1 ? "" : "s"})`;
}
