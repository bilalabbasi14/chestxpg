import { RegionStripView } from "./RegionStripView";
import { stepLabel } from "./playback";
import local from "./study.module.css";
import type { State, StepView } from "./types";

export interface StepPanelProps {
  view: StepView;
  before: State | null;
  coverage: string[];
}

/** The selected step: what ran, its budget, and the regions after it (design §3.4). */
export function StepPanel({ view, coverage }: StepPanelProps) {
  const { record } = view;
  return (
    <section aria-label="Step panel" className={local.panel}>
      <h3>{stepLabel(view)}</h3>
      <dl className={local.kv}>
        <dt>node</dt>
        <dd>{record.node_id ?? "—"}</dd>
        <dt>kind</dt>
        <dd>{record.kind}</dd>
        <dt>outcome</dt>
        <dd>{record.outcome ?? "—"}</dd>
        <dt>calls used</dt>
        <dd>{record.calls_used}</dd>
        <dt>budget_remaining</dt>
        <dd>{record.budget_remaining}</dd>
        <dt>calls_reserved</dt>
        <dd>{record.delta.budget.calls_reserved}</dd>
      </dl>
      <h4>Regions after this step</h4>
      <RegionStripView state={view.state_after ?? null} coverage={coverage} />
    </section>
  );
}
