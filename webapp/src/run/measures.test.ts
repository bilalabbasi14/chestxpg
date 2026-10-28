import { describe, expect, it } from "vitest";

import openapi from "../api/openapi.json";
import { RUN } from "../test-fixtures";
import {
  NOT_COMPUTED,
  formatCodeCount,
  formatRate,
  formatStats,
  measureSections,
  type MeasureField,
  type MeasureRow,
  type SectionId,
} from "./measures";
import type { GroupMeasures } from "./types";

// The dashboard groups (design §3.6; decision 0011). Typed over every summary field, so a
// new measure in the API schema fails the typecheck until it is placed here.
const EXPECTED: Record<MeasureField, SectionId> = {
  region_coverage: "coverage",
  not_assessed_by_region: "coverage",
  limitation_sentence_rate: "coverage",
  limitation_sentences_per_study: "coverage",
  traceability_structural: "coverage",
  traceability_verified: "coverage",
  other_rate: "coverage",
  studies_with_other: "coverage",
  other_naming_active: "coverage",
  studies_with_other_naming_active: "coverage",
  other_naming_active_by_region: "coverage",
  unanswered_pertinent_negatives: "coverage",
  studies_with_unanswered: "coverage",
  study_normal: "coverage",
  report_words: "coverage",
  report_sentences: "coverage",
  failures_by_code: "failures",
  forced_template_by_cause: "failures",
  failures_by_node: "failures",
  budget_floor_by_decision_node: "failures",
  budget_floor_by_trigger: "failures",
  decide_visits: "failures",
  template_check_failed: "failures",
  template_check_failed_by_check: "failures",
  conflicts_handled: "conflicts",
  conflicts_advisory: "conflicts",
  certainty_mismatch: "conflicts",
  side_inconsistency: "conflicts",
  side_inconsistency_by_concept: "conflicts",
  advice_adherence: "guidance",
  discarded_advice: "guidance",
  guidance_call_rate: "guidance",
  guidance_calls_per_study: "guidance",
  calls_per_study: "cost",
  tokens_in_per_study: "cost",
  tokens_out_per_study: "cost",
  latency_s_per_study: "cost",
  wall_clock_s_per_study: "cost",
  gpu_seconds_per_study: "cost",
  per_node: "cost",
};
// Fields whose value is a map: one row per key.
const ITEMISED: MeasureField[] = [
  "not_assessed_by_region",
  "other_naming_active_by_region",
  "failures_by_code",
  "forced_template_by_cause",
  "failures_by_node",
  "budget_floor_by_decision_node",
  "budget_floor_by_trigger",
  "decide_visits",
  "template_check_failed_by_check",
  "side_inconsistency_by_concept",
  "conflicts_handled",
  "conflicts_advisory",
  "per_node",
];

function group(): GroupMeasures {
  const found = RUN.detail.summary.groups[0];
  if (found === undefined) throw new Error("fixture summary has no group");
  return found;
}

function rowsBySection(g: GroupMeasures): [SectionId, MeasureRow][] {
  return measureSections(g).flatMap((s) =>
    s.blocks.flatMap((b) => b.rows.map((r): [SectionId, MeasureRow] => [s.id, r])),
  );
}

const rate = (numerator: number, denominator: number, value: number | null) => ({
  numerator,
  denominator,
  value,
});

describe("measureSections", () => {
  it("has the five dashboard groups in order", () => {
    expect(measureSections(group()).map((s) => s.id)).toEqual([
      "coverage",
      "failures",
      "conflicts",
      "guidance",
      "cost",
    ]);
  });

  it("shows every measure of the fixture summary exactly once, in its group", () => {
    const g = group();
    const primary = rowsBySection(g).filter(([, r]) => !r.ref);
    const fields = Object.keys(EXPECTED) as MeasureField[];

    for (const field of fields) {
      const rows = primary.filter(([, r]) => r.field === field);
      if (ITEMISED.includes(field)) {
        const keys = Object.keys(g[field] as Record<string, unknown>).sort();
        expect(rows.map(([, r]) => r.item).sort(), field).toEqual(keys);
      } else {
        expect(rows.length, field).toBe(1);
        expect(rows[0]?.[1].item, field).toBeNull();
      }
      for (const [section] of rows) expect(section, field).toBe(EXPECTED[field]);
    }
    expect(primary.every(([, r]) => r.field in EXPECTED)).toBe(true);
  });

  it("lists every FailureCode of the API schema, zeros included", () => {
    const codes = openapi.components.schemas.FailureCode.enum;
    const failures = rowsBySection(group()).filter(
      ([s, r]) => s === "failures" && r.field === "failures_by_code",
    );

    expect(failures.map(([, r]) => r.item).sort()).toEqual([...codes].sort());
    expect(failures.some(([, r]) => r.text.startsWith("0 total"))).toBe(true);
  });

  it("shows the unmapped-concept rate in coverage as a reference to its failure row", () => {
    const rows = rowsBySection(group());
    const refs = rows.filter(([, r]) => r.ref);
    const unmapped = refs.find(([, r]) => r.item === "concept_unmapped");

    expect(unmapped?.[0]).toBe("coverage");
    expect(unmapped?.[1].field).toBe("failures_by_code");
    for (const [, ref] of refs) {
      expect(
        rows.some(([, r]) => !r.ref && r.field === ref.field && r.item === ref.item),
        `${ref.field}.${String(ref.item)}`,
      ).toBe(true);
    }
  });

  it("shows decisions with and without a suggested action", () => {
    const g = group();
    const guidance = measureSections(g).find((s) => s.id === "guidance");
    const texts = guidance?.blocks.flatMap((b) => b.rows.map((r) => `${r.label}: ${r.text}`));
    const advised = g.discarded_advice.denominator;
    const suggested = g.advice_adherence.denominator;

    expect(texts?.join("\n")).toContain(`with a suggested action: ${String(suggested)}`);
    expect(texts?.join("\n")).toContain(`without: ${String(advised - suggested)}`);
  });

  it("shows 'not computed' for measures the summary did not compute", () => {
    const g = { ...group(), unanswered_pertinent_negatives: null, studies_with_unanswered: null };
    const coverage = rowsBySection(g).filter(([s]) => s === "coverage");
    const unanswered = coverage.filter(([, r]) =>
      ["unanswered_pertinent_negatives", "studies_with_unanswered"].includes(r.field),
    );

    expect(unanswered.map(([, r]) => r.text)).toEqual([NOT_COMPUTED, NOT_COMPUTED]);
  });
});

describe("conflict groups (decision 0011: advisory vs handled)", () => {
  const g = {
    ...group(),
    conflicts_advisory: { llm_flag: { total: 2, by_status: { open: 2 } } },
    conflicts_handled: {
      support_disagreement: { total: 3, by_status: { downgraded: 3 } },
      side_conflict: { total: 1, by_status: { resolved: 1 } },
    },
  };

  function blocks() {
    const conflicts = measureSections(g).find((s) => s.id === "conflicts");
    if (conflicts === undefined) throw new Error("no conflicts section");
    return conflicts.blocks;
  }

  it("puts advisory types only in the labelled advisory group", () => {
    const advisory = blocks().filter((b) => b.tone === "advisory");

    expect(advisory).toHaveLength(1);
    expect(advisory[0]?.title).toMatch(/advisory/i);
    expect(advisory[0]?.rows.map((r) => r.item)).toEqual(["llm_flag"]);
    expect(advisory[0]?.rows.every((r) => r.field === "conflicts_advisory")).toBe(true);
  });

  it("never puts an advisory type among the resolved ones, and vice versa", () => {
    const resolved = blocks().filter((b) => b.tone === "resolved");
    const resolvedItems = resolved.flatMap((b) => b.rows.map((r) => r.item));

    expect(resolved).toHaveLength(1);
    expect(resolvedItems).not.toContain("llm_flag");
    expect(resolvedItems).toEqual(
      expect.arrayContaining(["support_disagreement", "side_conflict"]),
    );
    expect(resolved[0]?.rows.some((r) => r.field === "conflicts_advisory")).toBe(false);
  });

  it("says so when a conflict group is empty", () => {
    const empty = { ...g, conflicts_advisory: {} };
    const advisory = measureSections(empty)
      .find((s) => s.id === "conflicts")
      ?.blocks.find((b) => b.tone === "advisory");

    expect(advisory?.rows).toEqual([]);
    expect(advisory?.empty).toBeTruthy();
  });
});

describe("formatRate", () => {
  it("shows the value with numerator and denominator", () => {
    expect(formatRate(rate(35, 35, 1))).toBe("100.0% (35 / 35)");
    expect(formatRate(rate(1, 8, 0.125))).toBe("12.5% (1 / 8)");
    expect(formatRate(rate(0, 2, 0))).toBe("0.0% (0 / 2)");
  });

  it("shows a zero denominator as n/a, never 0%", () => {
    const text = formatRate(rate(0, 0, null));

    expect(text).toBe("n/a (0 / 0)");
    expect(text).not.toContain("%");
  });

  it("passes 'not computed' through", () => {
    expect(formatRate(null)).toBe(NOT_COMPUTED);
    expect(formatRate(undefined)).toBe(NOT_COMPUTED);
  });
});

describe("formatStats and formatCodeCount", () => {
  it("shows mean, median and max over n studies", () => {
    expect(formatStats({ n: 5, total: 66, mean: 13.2, median: 13, max: 15 })).toBe(
      "mean 13.2 · median 13 · max 15 (n = 5)",
    );
    expect(formatStats({ n: 2, total: 0.03, mean: 0.015, median: 0.015, max: 0.02 }, "s")).toBe(
      "mean 0.015 s · median 0.015 s · max 0.02 s (n = 2)",
    );
  });

  it("shows no values as n/a", () => {
    expect(formatStats({ n: 0, total: null, mean: null, median: null, max: null })).toBe(
      "n/a (n = 0)",
    );
  });

  it("shows a code count with its studies rate", () => {
    expect(formatCodeCount({ total: 0, per_study: 0, studies: rate(0, 5, 0) })).toBe(
      "0 total · 0 per study · studies 0.0% (0 / 5)",
    );
  });
});
