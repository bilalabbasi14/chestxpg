// Grouping and formatting of a run's process measures for the summary dashboard (design
// §3.6; decision 0011). Every summary field is shown exactly once, in one of five groups;
// rates always show numerator and denominator, a zero denominator is "n/a" (never 0%), and
// measures the summary did not compute say so. Nothing is recomputed here.
import type { CodeCount, ConflictCount, GroupMeasures, NodeCost, Rate, Stats } from "./types";

export type SectionId = "coverage" | "failures" | "conflicts" | "guidance" | "cost";
export type MeasureField = Exclude<keyof GroupMeasures, "key" | "n_studies">;

export interface MeasureRow {
  /** The summary field shown; `item` is the key within it for map-valued fields. */
  field: MeasureField;
  item: string | null;
  label: string;
  text: string;
  /** A cross-reference to a row shown in another group (not a second copy of a measure). */
  ref: boolean;
}

export interface MeasureBlock {
  title: string | null;
  /** Conflicts only: resolved by the verifier, or advisory (decision 0011). */
  tone: "resolved" | "advisory" | null;
  rows: MeasureRow[];
  /** Shown when `rows` is empty. */
  empty: string | null;
}

export interface MeasureSection {
  id: SectionId;
  title: string;
  blocks: MeasureBlock[];
}

export const NOT_COMPUTED = "not computed";
export const NOT_APPLICABLE = "n/a";
export const UNMAPPED_CODE = "concept_unmapped";

/** Integers as they are; other numbers with at most three decimals. */
export function formatNumber(value: number): string {
  return Number.isInteger(value) ? String(value) : String(Number(value.toFixed(3)));
}

export function formatRate(rate: Rate | null | undefined): string {
  if (rate === null || rate === undefined) {
    return NOT_COMPUTED;
  }
  const counts = `(${String(rate.numerator)} / ${String(rate.denominator)})`;
  if (rate.denominator === 0 || rate.value === null) {
    return `${NOT_APPLICABLE} ${counts}`;
  }
  return `${(rate.value * 100).toFixed(1)}% ${counts}`;
}

export function formatStats(stats: Stats, unit = ""): string {
  const n = `(n = ${String(stats.n)})`;
  if (stats.n === 0 || stats.mean === null || stats.median === null || stats.max === null) {
    return `${NOT_APPLICABLE} ${n}`;
  }
  const u = unit === "" ? "" : ` ${unit}`;
  return (
    `mean ${formatNumber(stats.mean)}${u} · median ${formatNumber(stats.median)}${u}` +
    ` · max ${formatNumber(stats.max)}${u} ${n}`
  );
}

export function formatCodeCount(count: CodeCount): string {
  const perStudy = count.per_study === null ? NOT_APPLICABLE : formatNumber(count.per_study);
  return `${String(count.total)} total · ${perStudy} per study · studies ${formatRate(count.studies)}`;
}

export function formatConflictCount(count: ConflictCount): string {
  const statuses = Object.entries(count.by_status)
    .map(([status, n]) => `${status} ${String(n)}`)
    .join(", ");
  return statuses === ""
    ? `${String(count.total)} total`
    : `${String(count.total)} total (${statuses})`;
}

export function formatNodeCost(cost: NodeCost): string {
  const perStudy =
    cost.calls_per_study === null ? NOT_APPLICABLE : formatNumber(cost.calls_per_study);
  return (
    `${String(cost.calls)} calls · ${perStudy} per study · tokens ${String(cost.tokens_in)} in` +
    ` / ${String(cost.tokens_out)} out · ${formatNumber(cost.latency_s)} s`
  );
}

function formatCounts(counts: Record<string, number>): string {
  return Object.entries(counts)
    .map(([key, n]) => `${key} ${String(n)}`)
    .join(" · ");
}

function row(field: MeasureField, label: string, text: string, item: string | null = null) {
  return { field, item, label, text, ref: false };
}

function block(
  title: string | null,
  rows: MeasureRow[],
  tone: MeasureBlock["tone"] = null,
  empty: string | null = null,
): MeasureBlock {
  return { title, tone, rows, empty };
}

function coverage(g: GroupMeasures): MeasureSection {
  const unmapped = g.failures_by_code[UNMAPPED_CODE];
  return {
    id: "coverage",
    title: "Coverage and traceability",
    blocks: [
      block("Regions", [
        row("region_coverage", "Region coverage (assessed or not_assessed)", formatRate(g.region_coverage)),
        ...Object.entries(g.not_assessed_by_region).map(([region, r]) =>
          row("not_assessed_by_region", `not_assessed: ${region}`, formatRate(r), region),
        ),
        row(
          "limitation_sentence_rate",
          "Limitation sentence for each not_assessed region",
          formatRate(g.limitation_sentence_rate),
        ),
        row(
          "limitation_sentences_per_study",
          "Limitation sentences per study",
          formatStats(g.limitation_sentences_per_study),
        ),
      ]),
      block("Traceability", [
        row("traceability_structural", "Structural (sentences citing entries)", formatRate(g.traceability_structural)),
        row("traceability_verified", "Verified (cited entries exist)", formatRate(g.traceability_verified)),
      ]),
      block("OTHER and unmapped concepts", [
        row("other_rate", "OTHER entries / all entries", formatRate(g.other_rate)),
        row("studies_with_other", "Studies with OTHER", formatRate(g.studies_with_other)),
        row(
          "other_naming_active",
          "OTHER entries naming an active concept / OTHER entries",
          formatRate(g.other_naming_active),
        ),
        row(
          "studies_with_other_naming_active",
          "Studies with OTHER naming an active concept",
          formatRate(g.studies_with_other_naming_active),
        ),
        ...Object.entries(g.other_naming_active_by_region).map(([region, c]) =>
          row(
            "other_naming_active_by_region",
            `OTHER naming an active concept: ${region}`,
            formatCodeCount(c),
            region,
          ),
        ),
        ...(unmapped === undefined
          ? []
          : [
              {
                field: "failures_by_code" as const,
                item: UNMAPPED_CODE,
                label: `Unmapped concepts (${UNMAPPED_CODE}, see Failures)`,
                text: formatCodeCount(unmapped),
                ref: true,
              },
            ]),
      ]),
      block("Pertinent negatives and study_normal", [
        row(
          "unanswered_pertinent_negatives",
          "Unanswered pertinent negatives",
          formatRate(g.unanswered_pertinent_negatives),
        ),
        row(
          "studies_with_unanswered",
          "Studies with unanswered pertinent negatives",
          formatRate(g.studies_with_unanswered),
        ),
        row("study_normal", "study_normal distribution", formatCounts(g.study_normal)),
      ]),
      block("Reports", [
        row("report_words", "Report words per study", formatStats(g.report_words)),
        row("report_sentences", "Report sentences per study", formatStats(g.report_sentences)),
      ]),
    ],
  };
}

function failures(g: GroupMeasures): MeasureSection {
  return {
    id: "failures",
    title: "Failures",
    blocks: [
      block(
        "By failure code (zeros included)",
        Object.entries(g.failures_by_code).map(([code, c]) =>
          row("failures_by_code", code, formatCodeCount(c), code),
        ),
      ),
      block(
        "By node (codes that occur there)",
        Object.entries(g.failures_by_node).map(([node, codes]) =>
          row(
            "failures_by_node",
            node,
            Object.entries(codes)
              .map(([code, c]) => `${code}: ${formatCodeCount(c)}`)
              .join("; "),
            node,
          ),
        ),
        null,
        "No failures recorded.",
      ),
      block(
        "budget_floor by decision node (one per refused visit) and DECIDE visits",
        [
          ...Object.entries(g.budget_floor_by_decision_node).map(([node, c]) =>
            row("budget_floor_by_decision_node", node, formatCodeCount(c), node),
          ),
          ...Object.entries(g.decide_visits).map(([node, n]) =>
            row("decide_visits", `visits: ${node}`, String(n), node),
          ),
        ],
        null,
        "No decisions recorded.",
      ),
      block(
        "budget_floor by trigger edge",
        Object.entries(g.budget_floor_by_trigger).map(([edge, c]) =>
          row("budget_floor_by_trigger", edge, formatCodeCount(c), edge),
        ),
        null,
        "No trigger refused at the reserve.",
      ),
      block(
        "forced_template by cause",
        Object.entries(g.forced_template_by_cause).map(([cause, c]) =>
          row("forced_template_by_cause", cause, formatCodeCount(c), cause),
        ),
        null,
        "No causes recorded.",
      ),
      block("Checks of the code template's output", [
        row(
          "template_check_failed",
          "Studies with a failing check / studies with a forced template",
          formatRate(g.template_check_failed),
        ),
        ...Object.entries(g.template_check_failed_by_check).map(([check, n]) =>
          row("template_check_failed_by_check", `failing: ${check}`, String(n), check),
        ),
      ]),
    ],
  };
}

function conflicts(g: GroupMeasures): MeasureSection {
  return {
    id: "conflicts",
    title: "Conflicts",
    blocks: [
      block(
        "Resolved by the verifier",
        [
          ...Object.entries(g.conflicts_handled).map(([type, c]) =>
            row("conflicts_handled", type, formatConflictCount(c), type),
          ),
          row("certainty_mismatch", "certainty_mismatch (sided vs unsided)", formatCodeCount(g.certainty_mismatch)),
        ],
        "resolved",
      ),
      block(
        "Advisory: flagged, never resolved, not used in conflict statistics",
        Object.entries(g.conflicts_advisory).map(([type, c]) =>
          row("conflicts_advisory", type, formatConflictCount(c), type),
        ),
        "advisory",
        "None recorded.",
      ),
      block("Cross-region side inconsistency (not a verifier conflict)", [
        row(
          "side_inconsistency",
          "Studies with a finding bilateral in one region and one-sided in another",
          formatRate(g.side_inconsistency),
        ),
        ...Object.entries(g.side_inconsistency_by_concept).map(([concept, r]) =>
          row("side_inconsistency_by_concept", concept, formatRate(r), concept),
        ),
      ]),
    ],
  };
}

function guidance(g: GroupMeasures): MeasureSection {
  const advised = g.discarded_advice.denominator;
  const suggested = g.advice_adherence.denominator;
  const without = advised >= suggested ? String(advised - suggested) : NOT_APPLICABLE;
  return {
    id: "guidance",
    title: "Guidance",
    blocks: [
      block(null, [
        row(
          "advice_adherence",
          "Advice adherence (followed / decisions with a suggested action)",
          formatRate(g.advice_adherence),
        ),
        row(
          "discarded_advice",
          "Discarded advice (discarded / decisions with advice)",
          formatRate(g.discarded_advice),
        ),
        {
          field: "advice_adherence",
          item: null,
          label: "Decisions with advice (the two denominators above)",
          text: `${String(advised)}; with a suggested action: ${String(suggested)}; without: ${without}`,
          ref: true,
        },
        row(
          "guidance_call_rate",
          "Guidance-call rate (decisions with a guidance call / decisions)",
          formatRate(g.guidance_call_rate),
        ),
        row("guidance_calls_per_study", "Guidance calls per study", formatStats(g.guidance_calls_per_study)),
      ]),
    ],
  };
}

function cost(g: GroupMeasures): MeasureSection {
  return {
    id: "cost",
    title: "Cost",
    blocks: [
      block("Per study", [
        row("calls_per_study", "Calls", formatStats(g.calls_per_study)),
        row("tokens_in_per_study", "Tokens in", formatStats(g.tokens_in_per_study)),
        row("tokens_out_per_study", "Tokens out", formatStats(g.tokens_out_per_study)),
        row(
          "latency_s_per_study",
          "Latency (sum of call latencies)",
          formatStats(g.latency_s_per_study, "s"),
        ),
        row("wall_clock_s_per_study", "Wall-clock time", formatStats(g.wall_clock_s_per_study, "s")),
        row("gpu_seconds_per_study", "GPU time", formatStats(g.gpu_seconds_per_study, "s")),
      ]),
      block(
        "Per node",
        Object.entries(g.per_node).map(([node, c]) =>
          row("per_node", node, formatNodeCost(c), node),
        ),
        null,
        "No calls logged.",
      ),
    ],
  };
}

/** The dashboard's five groups for one summary group (run, arm, graph). */
export function measureSections(group: GroupMeasures): MeasureSection[] {
  return [coverage(group), failures(group), conflicts(group), guidance(group), cost(group)];
}
