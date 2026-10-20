// Grouping and formatting of a run's process measures (decision 0011; design §3.6).
// Stub: implemented with the summary dashboard.
import type { CodeCount, ConflictCount, GroupMeasures, NodeCost, Rate, Stats } from "./types";

export type SectionId = "coverage" | "failures" | "conflicts" | "guidance" | "cost";
export type MeasureField = Exclude<keyof GroupMeasures, "key" | "n_studies">;

export interface MeasureRow {
  field: MeasureField;
  item: string | null;
  label: string;
  text: string;
  ref: boolean;
}

export interface MeasureBlock {
  title: string | null;
  tone: "resolved" | "advisory" | null;
  rows: MeasureRow[];
  empty: string | null;
}

export interface MeasureSection {
  id: SectionId;
  title: string;
  blocks: MeasureBlock[];
}

export const NOT_COMPUTED = "not computed";
export const NOT_APPLICABLE = "n/a";

function pending(): never {
  throw new Error("not implemented");
}

export function formatRate(_rate: Rate | null | undefined): string {
  return pending();
}

export function formatStats(_stats: Stats, _unit = ""): string {
  return pending();
}

export function formatCodeCount(_count: CodeCount): string {
  return pending();
}

export function formatConflictCount(_count: ConflictCount): string {
  return pending();
}

export function formatNodeCost(_cost: NodeCost): string {
  return pending();
}

export function measureSections(_group: GroupMeasures): MeasureSection[] {
  return pending();
}
