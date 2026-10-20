// Validation report (GET /graphs/{id}/validation) -> panel rows and canvas highlights.
// A B5 failure the API marks `placeholder_cap` is the seed's only expected failure until
// P0 sets the call cap (decision 0012): it is shown as expected, not as an error.
import { keyedEdges } from "./elements";
import type { Graph, Highlight, ValidationReport } from "./types";

export const EXPECTED_UNTIL_P0 = "expected until P0";
const PLACEHOLDER_CAP = "placeholder_cap";

export type CheckTone = "passed" | "failed" | "skipped" | "expected";

export type Location =
  | { kind: "node"; id: string }
  | { kind: "edge"; source: string; target: string };

export interface IssueRow {
  message: string;
  location: string | null;
  expected: boolean; // the B5 placeholder cap (decision 0012)
  highlight: Highlight | null; // null: graph-level, or not an element of this graph
}

export interface CheckRow {
  check: string;
  status: string;
  tone: CheckTone;
  label: string;
  issues: IssueRow[];
  skippedReason: string | null;
}

/** "node:<id>", "edge:<source>-><target>" (decision 0013 amendment); None is graph-level. */
export function parseLocation(location: string | null): Location | null {
  if (location === null) return null;
  if (location.startsWith("node:")) {
    const id = location.slice("node:".length);
    return id === "" ? null : { kind: "node", id };
  }
  if (location.startsWith("edge:")) {
    const rest = location.slice("edge:".length);
    const arrow = rest.indexOf("->");
    if (arrow <= 0 || arrow + 2 >= rest.length) return null;
    return { kind: "edge", source: rest.slice(0, arrow), target: rest.slice(arrow + 2) };
  }
  return null;
}

/** The canvas elements a failure location names; every edge of the pair for an edge. */
export function highlightOf(location: string | null, graph: Graph): Highlight | null {
  const parsed = parseLocation(location);
  if (parsed === null) return null;
  if (parsed.kind === "node") {
    return graph.nodes.some((n) => n.id === parsed.id) ? { nodes: [parsed.id], edges: [] } : null;
  }
  const edges = keyedEdges(graph.edges)
    .filter((k) => k.edge.source === parsed.source && k.edge.target === parsed.target)
    .map((k) => k.id);
  return edges.length === 0 ? null : { nodes: [], edges };
}

export function checkRows(report: ValidationReport, graph: Graph): CheckRow[] {
  return report.checks.map((check) => {
    const issues = check.failures.map((f) => ({
      message: f.message,
      location: f.location,
      expected: f.reason === PLACEHOLDER_CAP,
      highlight: highlightOf(f.location, graph),
    }));
    const expected =
      check.status === "failed" && issues.length > 0 && issues.every((i) => i.expected);
    const tone: CheckTone = expected ? "expected" : check.status;
    return {
      check: check.check,
      status: check.status,
      tone,
      label: expected ? EXPECTED_UNTIL_P0 : check.status,
      issues,
      skippedReason: check.skipped_reason ?? null,
    };
  });
}

function plural(n: number, word: string): string {
  return `${String(n)} ${word}${n === 1 ? "" : "s"}`;
}

/** One line for the panel's top: failures, the expected cap failure, skipped checks. */
export function summaryLine(report: ValidationReport): string {
  const tones = report.checks.map((c) =>
    c.status === "failed" &&
    c.failures.length > 0 &&
    c.failures.every((f) => f.reason === PLACEHOLDER_CAP)
      ? "expected"
      : c.status,
  );
  const failed = tones.filter((t) => t === "failed").length;
  const expected = tones.includes("expected");
  const skipped = tones.filter((t) => t === "skipped").length;
  let line: string;
  if (failed > 0) {
    line = `${plural(failed, "check")} failed`;
    if (expected) line += `; the B5 call-cap failure is ${EXPECTED_UNTIL_P0}`;
  } else if (expected) {
    line = `All checks passed except B5, ${EXPECTED_UNTIL_P0} (the call cap is a placeholder)`;
  } else {
    line = "All checks passed";
  }
  if (skipped > 0) line += `; ${plural(skipped, "check")} skipped`;
  return `${line}.`;
}
