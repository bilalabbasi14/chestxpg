import { describe, expect, it } from "vitest";

import { scenario } from "../test-fixtures";
import { citedEntries, finalCheckRows, removedSentences, reportVersions } from "./report";
import type { EvidenceEntry, Report, ReportSentence, StudyRecord } from "./types";

function cardiomegaly(): StudyRecord {
  return scenario("cardiomegaly-probable").study;
}

function evidence(study: StudyRecord): EvidenceEntry[] {
  return study.final_state.evidence ?? [];
}

function sentence(study: StudyRecord, text: string): ReportSentence {
  const found = study.final_state.report?.sentences?.find((s) => s.text === text);
  if (found === undefined) throw new Error(`no sentence ${text}`);
  return found;
}

describe("citedEntries (sentence -> evidence)", () => {
  it.fails("maps a finding sentence to the entries it cites and their source nodes", () => {
    const study = cardiomegaly();
    const cited = citedEntries(sentence(study, "Probable cardiomegaly."), evidence(study));

    expect(cited.entries.length).toBe(2);
    expect(cited.entries.every((e) => e.concept === "CARDIOMEGALY")).toBe(true);
    expect(cited.sourceNodes).toEqual(["assess_heart"]);
    expect(cited.missing).toEqual([]);
    expect(cited.region).toBeNull();
  });

  it.fails("maps a negative sentence to entries from several regions", () => {
    const study = cardiomegaly();
    const cited = citedEntries(sentence(study, "No pneumothorax."), evidence(study));

    expect(cited.entries.map((e) => e.region).sort()).toEqual(["lung_left", "lung_right", "pleura"]);
    expect(cited.sourceNodes).toEqual(["assess_lung_right", "assess_lung_left", "assess_pleura"]);
  });

  it.fails("lists cited IDs that are not in the evidence, and a limitation's region", () => {
    const study = cardiomegaly();
    const limitation: ReportSentence = {
      text: "The heart is not adequately assessed.",
      entry_ids: ["ghost"],
      kind: "limitation",
      region: "heart",
    };
    const cited = citedEntries(limitation, evidence(study));

    expect(cited.entries).toEqual([]);
    expect(cited.missing).toEqual(["ghost"]);
    expect(cited.region).toBe("heart");
  });
});

describe("reports and final check", () => {
  it.fails("lists the report versions in order, the final one last", () => {
    const study = cardiomegaly();
    const versions = reportVersions(study);

    expect(versions.map((r) => r.version)).toEqual(
      [...study.report_versions.map((r) => r.version)].sort((a, b) => a - b),
    );
    expect(versions.at(-1)?.text).toBe(study.final_state.report?.text);
  });

  it.fails("shows every final check as pass, fail or not run", () => {
    expect(
      finalCheckRows({
        coverage: true,
        traceability: false,
        contradiction: null,
        laterality: true,
        negative_provenance: true,
      }),
    ).toEqual([
      { check: "coverage", result: "pass" },
      { check: "traceability", result: "fail" },
      { check: "contradiction", result: "not run" },
      { check: "laterality", result: "pass" },
      { check: "negative_provenance", result: "pass" },
    ]);
    expect(finalCheckRows(null).every((r) => r.result === "not run")).toBe(true);
  });
});

describe("removedSentences", () => {
  it.fails("lists none for the demo studies", () => {
    expect(removedSentences(cardiomegaly())).toEqual([]);
  });

  it.fails("lists unsupported negatives and sentences dropped by a regeneration", () => {
    const study = cardiomegaly();
    const final = study.final_state.report as Report;
    const earlier: Report = {
      ...final,
      version: 1,
      sentences: [
        ...(final.sentences ?? []),
        { text: "No fracture.", entry_ids: [], kind: "negative", region: null },
      ],
    };
    const changed: StudyRecord = {
      ...study,
      report_versions: [earlier, { ...final, version: 2 }],
      final_state: {
        ...study.final_state,
        report: { ...final, version: 2 },
        failures: [
          {
            step: 20,
            node_id: "final_check",
            code: "unsupported_negative",
            detail: "No edema.",
            cause: null,
          },
        ],
      },
    };

    expect(removedSentences(changed)).toEqual([
      { text: "No edema.", reason: "unsupported negative removed by the final check (R3)", version: null },
      { text: "No fracture.", reason: "in version 1, not in the final version", version: 1 },
    ]);
  });
});
