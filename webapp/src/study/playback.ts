// Study playback derivations (design §3.4; decisions 0011, 0013). Pure functions over the
// API's step records: nothing is replayed or recomputed here (the API sends the state after
// each step).
import { keyedEdges } from "../graph/elements";
import type { Graph, Highlight } from "../graph/types";
import type { MeasureSummary } from "../run/types";
import type { EvidenceEntry, State, StepView, StudySteps, Support } from "./types";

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


export function attemptsOf(steps: StepView[]): number[] {
  return [...new Set(steps.map((v) => v.record.attempt))].sort((a, b) => a - b);
}

const KIND_ORDER: Record<string, number> = { study_start: 0, node: 1, study_end: 2 };

/** One attempt's steps in playback order: its study_start, its node records by step, and
 * the study_end (logged once per study, after the final attempt). */
export function playbackSteps(steps: StepView[], attempt: number): StepView[] {
  return steps
    .filter((v) => v.record.attempt === attempt)
    .sort(
      (a, b) =>
        (KIND_ORDER[a.record.kind] ?? 1) - (KIND_ORDER[b.record.kind] ?? 1) ||
        a.record.step - b.record.step,
    );
}

/** Unique per record: study_start, node and study_end share step numbers (decision 0013). */
export function stepKey(view: StepView): string {
  return `${String(view.record.attempt)}:${view.record.kind}:${String(view.record.step)}`;
}

export function stepLabel(view: StepView): string {
  const { kind, attempt, step, node_id } = view.record;
  if (kind === "study_start") return `study_start (attempt ${String(attempt)})`;
  if (kind === "study_end") return "study_end";
  return `step ${String(step)} · ${node_id ?? "?"}`;
}

/** The state a step started from: the previous step's state; none before study_start. */
export function stateBefore(sequence: StepView[], index: number): State | null {
  if (index <= 0) return null;
  return sequence[index - 1]?.state_after ?? null;
}

/** Agreement with the entry; null is neutral (classifier on an indeterminate entry, V7-12). */
function agreement(agrees: boolean | null): string {
  if (agrees === null) return "neutral";
  return agrees ? "agrees" : "disagrees";
}

function supportText(support: Support[] | undefined): string {
  if (support === undefined || support.length === 0) return "none";
  return support
    .map((s) => {
      const said = [s.assertion, s.side].filter((x) => x != null).join(", ");
      return `${s.source} ${agreement(s.agrees)}${said === "" ? "" : ` (${said})`}`;
    })
    .join("; ");
}

export function entryRow(entry: EvidenceEntry): EntryRow {
  return {
    entry_id: entry.entry_id,
    concept: entry.concept,
    assertion: entry.assertion,
    side: entry.side,
    zone: entry.zone,
    region: entry.region,
    source_node: entry.source_node,
    support: supportText(entry.support),
  };
}

/** The entries a step added, changed (with the fields that changed) and removed; removed
 * entries are looked up in the state before the step. */
export function evidenceDiff(view: StepView, before: State | null): EvidenceDiff {
  const { delta } = view.record;
  const previous = new Map((before?.evidence ?? []).map((e) => [e.entry_id, e]));
  return {
    added: (delta.evidence_added ?? []).map(entryRow),
    changed: (delta.evidence_changed ?? []).map((c) => {
      const old = c.before as Record<string, unknown>;
      const now = c.after as Record<string, unknown>;
      const names = [...new Set([...Object.keys(old), ...Object.keys(now)])];
      return {
        entry_id: c.entry_id,
        before: entryRow(c.before),
        after: entryRow(c.after),
        fields: names.filter((n) => JSON.stringify(old[n]) !== JSON.stringify(now[n])),
      };
    }),
    removed: (delta.evidence_removed ?? []).map((id) => {
      const entry = previous.get(id);
      return entry === undefined ? { entry_id: id, missing: true as const } : entryRow(entry);
    }),
  };
}

/** Which conflict types are advisory and which the verifier resolves: the run summary's
 * own split (decision 0011), so the app does not keep a second list. */
export function conflictClasses(summary: MeasureSummary): ConflictClasses {
  const advisory = new Set<string>();
  const resolved = new Set<string>();
  for (const group of summary.groups) {
    for (const type of Object.keys(group.conflicts_advisory)) advisory.add(type);
    for (const type of Object.keys(group.conflicts_handled)) resolved.add(type);
  }
  return { advisory, resolved };
}

export function conflictTone(type: string, classes: ConflictClasses): ConflictTone {
  if (classes.advisory.has(type)) return "advisory";
  if (classes.resolved.has(type)) return "resolved";
  return "unclassified";
}

export function conflictRows(view: StepView, classes: ConflictClasses): ConflictRow[] {
  const { delta } = view.record;
  return [
    ...(delta.conflicts_added ?? []).map((c) => ({
      change: "added" as const,
      type: c.type,
      status: c.status,
      before_status: null,
      entry_ids: c.entry_ids,
      tone: conflictTone(c.type, classes),
    })),
    ...(delta.conflicts_updated ?? []).map((c) => ({
      change: "updated" as const,
      type: c.after.type,
      status: c.after.status,
      before_status: c.before.status,
      entry_ids: c.after.entry_ids,
      tone: conflictTone(c.after.type, classes),
    })),
  ];
}

export function failureRows(view: StepView): FailureRow[] {
  return (view.record.delta.failures_added ?? []).map((f) => ({
    at: f.at,
    code: f.record.code,
    cause: f.record.cause ?? null,
    node_id: f.record.node_id,
    step: f.record.step,
    detail: f.record.detail,
  }));
}

/** Every region's status in `state`, coverage-list order first. */
export function regionStrip(state: State | null, coverage: string[]): RegionCell[] {
  const regions = state?.regions ?? {};
  const order = [...coverage, ...Object.keys(regions).filter((r) => !coverage.includes(r))];
  return order.map((region) => ({ region, status: regions[region]?.status ?? "absent" }));
}

const TRIGGERS = "TRIGGERS";

/** The path's nodes and the edges it took. A step from one triggered check to the next is
 * the next side trip of the same ASSESS_REGION node (decisions 0007, 0009), as in the viz
 * trace overlay. */
export function pathHighlight(graph: Graph, nodeIds: string[]): Highlight {
  const keyed = keyedEdges(graph.edges);
  const edges: string[] = [];
  for (let i = 1; i < nodeIds.length; i++) {
    const [before, after] = [nodeIds[i - 1], nodeIds[i]];
    const direct = keyed.find((k) => k.edge.source === before && k.edge.target === after);
    const sideTrip = keyed.find(
      (k) =>
        k.edge.relation === TRIGGERS &&
        k.edge.target === after &&
        keyed.some(
          (t) =>
            t.edge.relation === TRIGGERS && t.edge.source === k.edge.source && t.edge.target === before,
        ),
    );
    const taken = direct ?? sideTrip;
    if (taken !== undefined && !edges.includes(taken.id)) edges.push(taken.id);
  }
  return { nodes: [...new Set(nodeIds)], edges };
}

/** A visible warning when the API could not replay the step records to the logged final
 * state: the playback may then show a history the study did not have (decision 0013). */
export function replayWarning(steps: StudySteps): string | null {
  const caveat = "The playback may not show what the study did.";
  if (steps.replay_error != null) {
    return `Replay error: ${steps.replay_error}. ${caveat}`;
  }
  if (steps.replay_matches_final === false) {
    return `The replayed final state does not match the logged final state: the step records are incomplete. ${caveat}`;
  }
  return null;
}

export function noStepsNotice(steps: StudySteps): string | null {
  if (steps.available) return null;
  return `${steps.note ?? "No step records for this study."} Showing the path and the final state only.`;
}
