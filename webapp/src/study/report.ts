// Report view derivations (design §3.5; decisions 0010, 0011): versions, sentence ->
// evidence links, the final-check results and removed sentences, all from the study record.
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

export const FINAL_CHECKS = [
  "coverage",
  "traceability",
  "contradiction",
  "laterality",
  "negative_provenance",
] as const;

export interface RemovedSentence {
  text: string;
  reason: string;
  version: number | null;
}

/** Every report version in order, the final one last. */
export function reportVersions(study: StudyRecord): Report[] {
  const versions = [...study.report_versions].sort((a, b) => a.version - b.version);
  const final = study.final_state.report;
  if (versions.length === 0 && final != null) return [final];
  return versions;
}

/** The entries a sentence cites (decision 0010: every sentence traces to evidence), the
 * cited IDs not in the evidence, the nodes that recorded them, and a limitation's region. */
export function citedEntries(sentence: ReportSentence, evidence: EvidenceEntry[]): CitedEntries {
  const byId = new Map(evidence.map((e) => [e.entry_id, e]));
  const entries: EvidenceEntry[] = [];
  const missing: string[] = [];
  for (const id of sentence.entry_ids ?? []) {
    const entry = byId.get(id);
    if (entry === undefined) missing.push(id);
    else entries.push(entry);
  }
  return {
    entries,
    missing,
    sourceNodes: [...new Set(entries.map((e) => e.source_node))],
    region: sentence.region ?? null,
  };
}

/** The final check's results in the spec's order (§5.5); a check not run is "not run". */
export function finalCheckRows(result: FinalCheckResult | null | undefined): FinalCheckRow[] {
  return FINAL_CHECKS.map((check) => {
    const value = result?.[check];
    return { check, result: value == null ? "not run" : value ? "pass" : "fail" };
  });
}

export const UNSUPPORTED_NEGATIVE_REASON = "unsupported negative removed by the final check (R3)";

/** Sentences that are not in the final report: negatives the final check removed (logged as
 * `unsupported_negative` with the sentence as detail, decision 0010), then sentences of an
 * earlier version that the final version no longer has. */
export function removedSentences(study: StudyRecord): RemovedSentence[] {
  const removed: RemovedSentence[] = [];
  const seen = new Set<string>();
  for (const failure of study.final_state.failures ?? []) {
    if (failure.code === "unsupported_negative" && !seen.has(failure.detail)) {
      seen.add(failure.detail);
      removed.push({ text: failure.detail, reason: UNSUPPORTED_NEGATIVE_REASON, version: null });
    }
  }
  const versions = reportVersions(study);
  const final = new Set((versions.at(-1)?.sentences ?? []).map((s) => s.text));
  for (const report of versions.slice(0, -1)) {
    for (const sentence of report.sentences ?? []) {
      if (!final.has(sentence.text) && !seen.has(sentence.text)) {
        seen.add(sentence.text);
        removed.push({
          text: sentence.text,
          reason: `in version ${String(report.version)}, not in the final version`,
          version: report.version,
        });
      }
    }
  }
  return removed;
}
