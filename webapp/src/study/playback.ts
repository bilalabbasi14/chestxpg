// Study playback derivations (design §3.4; decisions 0011, 0013). Stub: implemented with
// the step playback and step panel.
import type { Graph, Highlight } from "../graph/types";
import type { MeasureSummary } from "../run/types";
import type { EvidenceEntry, State, StepView, StudySteps } from "./types";

export interface EntryRow {
  entry_id: string;
  concept: string;
  assertion: string;
  side: string;
  zone: string;
  region: string;
  source_node: string;
  support: string;
}

export interface EntryChangeRow {
  entry_id: string;
  before: EntryRow;
  after: EntryRow;
  fields: string[];
}

export interface EvidenceDiff {
  added: EntryRow[];
  changed: EntryChangeRow[];
  removed: (EntryRow | { entry_id: string; missing: true })[];
}

export type ConflictTone = "advisory" | "resolved" | "unclassified";

export interface ConflictClasses {
  advisory: ReadonlySet<string>;
  resolved: ReadonlySet<string>;
}

export interface ConflictRow {
  change: "added" | "updated";
  type: string;
  status: string;
  before_status: string | null;
  entry_ids: string[];
  tone: ConflictTone;
}

export interface FailureRow {
  at: number;
  code: string;
  cause: string | null;
  node_id: string | null;
  step: number;
  detail: string;
}

export type RegionStatusText = "pending" | "assessed" | "not_assessed" | "absent";

export interface RegionCell {
  region: string;
  status: RegionStatusText;
}

function pending(): never {
  throw new Error("not implemented");
}

export function attemptsOf(_steps: StepView[]): number[] {
  return pending();
}

export function playbackSteps(_steps: StepView[], _attempt: number): StepView[] {
  return pending();
}

export function stepKey(_view: StepView): string {
  return pending();
}

export function stepLabel(_view: StepView): string {
  return pending();
}

export function stateBefore(_sequence: StepView[], _index: number): State | null {
  return pending();
}

export function entryRow(_entry: EvidenceEntry): EntryRow {
  return pending();
}

export function evidenceDiff(_view: StepView, _before: State | null): EvidenceDiff {
  return pending();
}

export function conflictClasses(_summary: MeasureSummary): ConflictClasses {
  return pending();
}

export function conflictTone(_type: string, _classes: ConflictClasses): ConflictTone {
  return pending();
}

export function conflictRows(_view: StepView, _classes: ConflictClasses): ConflictRow[] {
  return pending();
}

export function failureRows(_view: StepView): FailureRow[] {
  return pending();
}

export function regionStrip(_state: State | null, _coverage: string[]): RegionCell[] {
  return pending();
}

export function pathHighlight(_graph: Graph, _nodeIds: string[]): Highlight {
  return pending();
}

export function replayWarning(_steps: StudySteps): string | null {
  return pending();
}

export function noStepsNotice(_steps: StudySteps): string | null {
  return pending();
}
