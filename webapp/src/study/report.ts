// Report view derivations (design §3.5; decision 0010). Stub: implemented with the report
// view.
import type {
  EvidenceEntry,
  FinalCheckResult,
  Report,
  ReportSentence,
  StudyRecord,
} from "./types";

export interface CitedEntries {
  entries: EvidenceEntry[];
  missing: string[];
  sourceNodes: string[];
  region: string | null;
}

export type CheckResult = "pass" | "fail" | "not run";

export interface FinalCheckRow {
  check: string;
  result: CheckResult;
}

export interface RemovedSentence {
  text: string;
  reason: string;
  version: number | null;
}

function pending(): never {
  throw new Error("not implemented");
}

export function reportVersions(_study: StudyRecord): Report[] {
  return pending();
}

export function citedEntries(_sentence: ReportSentence, _evidence: EvidenceEntry[]): CitedEntries {
  return pending();
}

export function finalCheckRows(_result: FinalCheckResult | null | undefined): FinalCheckRow[] {
  return pending();
}

export function removedSentences(_study: StudyRecord): RemovedSentence[] {
  return pending();
}
