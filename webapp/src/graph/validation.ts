// Validation report -> panel rows and highlights. Stub.
import type { Graph, Highlight, ValidationReport } from "./types";

export const EXPECTED_UNTIL_P0 = "expected until P0";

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

export function parseLocation(_location: string | null): Location | null {
  throw new Error("not implemented");
}

export function highlightOf(_location: string | null, _graph: Graph): Highlight | null {
  throw new Error("not implemented");
}

export function checkRows(_report: ValidationReport, _graph: Graph): CheckRow[] {
  throw new Error("not implemented");
}

export function summaryLine(_report: ValidationReport): string {
  throw new Error("not implemented");
}
