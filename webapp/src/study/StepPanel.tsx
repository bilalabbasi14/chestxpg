import rv from "../ui/reviewer.module.css";
import {
  conflictRows,
  evidenceDiff,
  failureRows,
  stepLabel,
  type ConflictClasses,
  type ConflictTone,
  type EntryRow,
} from "./playback";
import { RegionStripView } from "./RegionStripView";
import local from "./study.module.css";
import type { CallRecord, DecisionRecord, State, StepView } from "./types";

export interface StepPanelProps {
  view: StepView;
  before: State | null;
  coverage: string[];
  conflicts: ConflictClasses;
}

const TONE_LABEL: Record<ConflictTone, string> = {
  advisory: "advisory (flagged, never resolved)",
  resolved: "resolved by the verifier",
  unclassified: "unclassified (type not in the run summary)",
};

const ENTRY_COLUMNS: (keyof EntryRow)[] = [
  "concept",
  "assertion",
  "side",
  "zone",
  "region",
  "source_node",
  "support",
];

function EntryTable({ rows }: { rows: EntryRow[] }) {
  return (
    <table className={rv.table}>
      <thead>
        <tr>
          {ENTRY_COLUMNS.map((c) => (
            <th key={c}>{c}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.entry_id} title={r.entry_id}>
            {ENTRY_COLUMNS.map((c) => (
              <td key={c}>{r[c]}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function CallView({ call }: { call: CallRecord }) {
  return (
    <li style={{ marginBottom: "0.75rem" }}>
      <dl className={local.kv}>
        <dt>template</dt>
        <dd className={rv.mono}>{call.template_id}</dd>
        <dt>status</dt>
        <dd>
          <span
            className={`${rv.pill ?? ""} ${call.status === "ok" ? (rv.pillSuccess ?? "") : (rv.pillError ?? "")}`}
          >
            {call.status}
          </span>
        </dd>
        <dt>latency / tokens</dt>
        <dd>
          {call.latency_s} s · {call.tokens_in} in / {call.tokens_out} out
        </dd>
        <dt>model</dt>
        <dd className={rv.mono}>
          {call.model_id} {call.model_revision}
        </dd>
        <dt>parsed answer</dt>
        <dd>
          {call.parsed_output == null ? (
            <span className={rv.note}>none (unparsable or empty)</span>
          ) : (
            <pre className={local.raw}>{JSON.stringify(call.parsed_output, null, 2)}</pre>
          )}
        </dd>
      </dl>
      <details>
        <summary style={{ fontSize: "0.82rem", cursor: "pointer", color: "#475467" }}>
          raw output ({call.raw_output.length} characters)
        </summary>
        <pre className={local.raw}>{call.raw_output}</pre>
      </details>
    </li>
  );
}

function yesNo(value: boolean | null | undefined): string {
  return value == null ? "n/a" : value ? "yes" : "no";
}

function DecisionView({ decision }: { decision: DecisionRecord }) {
  return (
    <div role="group" aria-label="Decision" style={{ marginBottom: "0.5rem" }}>
      <p style={{ fontSize: "0.85rem", margin: "0.25rem 0" }}>
        admissible actions: {decision.admissible.join(", ")}
      </p>
      <p style={{ fontSize: "0.85rem", margin: "0.25rem 0" }}>advice:</p>
      <pre className={local.raw}>
        {decision.advice_text === "" ? "(none: no guidance call)" : decision.advice_text}
      </pre>
      <ul style={{ fontSize: "0.85rem", paddingLeft: "1rem", margin: "0.25rem 0" }}>
        <li>suggested action: {decision.suggested_action ?? "none"}</li>
        <li>chosen action: {decision.chosen_action}</li>
        <li>adherence: {yesNo(decision.adherence)}</li>
        <li>discarded advice: {yesNo(decision.discarded)}</li>
      </ul>
    </div>
  );
}

/** The selected step (design §3.4): what ran, its budget, its model calls, the evidence it
 * changed, conflicts and failures it added, a DECIDE's two-step choice, and the regions. */
export function StepPanel({ view, before, coverage, conflicts }: StepPanelProps) {
  const { record } = view;
  const diff = evidenceDiff(view, before);
  const conflictList = conflictRows(view, conflicts);
  const failures = failureRows(view);
  return (
    <section aria-label="Step panel" className={local.panel}>
      <h3>{stepLabel(view)}</h3>
      <dl className={local.kv}>
        <dt>node</dt>
        <dd className={rv.mono}>{record.node_id ?? "—"}</dd>
        <dt>kind</dt>
        <dd>
          <span className={`${rv.pill ?? ""} ${rv.pillNeutral ?? ""}`}>{record.kind}</span>
        </dd>
        <dt>outcome</dt>
        <dd>
          {record.outcome != null ? (
            <span
              className={`${rv.pill ?? ""} ${record.outcome === "ok" ? (rv.pillSuccess ?? "") : (rv.pillWarning ?? "")}`}
            >
              {record.outcome}
            </span>
          ) : (
            "—"
          )}
        </dd>
        <dt>calls used</dt>
        <dd>{record.calls_used}</dd>
        <dt>budget remaining</dt>
        <dd>{record.budget_remaining}</dd>
        <dt>calls reserved</dt>
        <dd>{record.delta.budget.calls_reserved}</dd>
      </dl>

      {view.decisions.length > 0 && (
        <>
          <h4>Decision (guidance and controller)</h4>
          {view.decisions.map((d, i) => (
            <DecisionView key={i} decision={d} />
          ))}
        </>
      )}

      <h4>Model calls ({view.calls.length})</h4>
      {view.calls.length === 0 ? (
        <p className={rv.note}>None at this step.</p>
      ) : (
        <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {view.calls.map((c) => (
            <CallView key={c.call_id} call={c} />
          ))}
        </ul>
      )}

      <h4>Evidence changes</h4>
      {record.kind === "study_start" && (
        <p className={rv.note}>Initial state of attempt {record.attempt}.</p>
      )}
      {diff.added.length + diff.changed.length + diff.removed.length === 0 ? (
        <p className={rv.note}>No evidence changed.</p>
      ) : (
        <>
          {diff.added.length > 0 && (
            <>
              <p>
                Added{" "}
                <span className={`${rv.pill ?? ""} ${rv.pillSuccess ?? ""}`}>{diff.added.length}</span>
              </p>
              <EntryTable rows={diff.added} />
            </>
          )}
          {diff.changed.length > 0 && (
            <>
              <p>
                Changed{" "}
                <span className={`${rv.pill ?? ""} ${rv.pillWarning ?? ""}`}>{diff.changed.length}</span>
              </p>
              <ul style={{ fontSize: "0.85rem", paddingLeft: "1rem" }}>
                {diff.changed.map((c) => (
                  <li key={c.entry_id} title={c.entry_id}>
                    {c.after.concept} ({c.after.region}, {c.after.source_node}):{" "}
                    {c.fields.map((f) => {
                      const key = f as keyof EntryRow;
                      const shown = ENTRY_COLUMNS.includes(key);
                      return (
                        <span key={f}>
                          {f}
                          {shown ? `: ${c.before[key]} → ${c.after[key]}` : " changed"};{" "}
                        </span>
                      );
                    })}
                  </li>
                ))}
              </ul>
            </>
          )}
          {diff.removed.length > 0 && (
            <>
              <p>
                Removed{" "}
                <span className={`${rv.pill ?? ""} ${rv.pillError ?? ""}`}>{diff.removed.length}</span>
              </p>
              <ul style={{ fontSize: "0.85rem", paddingLeft: "1rem" }}>
                {diff.removed.map((r) => (
                  <li key={r.entry_id} title={r.entry_id}>
                    {"missing" in r
                      ? `${r.entry_id} (not in the previous state)`
                      : `${r.concept} (${r.assertion}, ${r.side}, ${r.region}, ${r.source_node})`}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}

      <h4>Conflicts</h4>
      {conflictList.length === 0 ? (
        <p className={rv.note}>None added or updated.</p>
      ) : (
        <ul style={{ fontSize: "0.85rem", paddingLeft: "1rem" }}>
          {conflictList.map((c, i) => (
            <li key={i} className={local[c.tone] ?? ""} data-tone={c.tone}>
              <strong>{TONE_LABEL[c.tone]}</strong>: {c.type} {c.change}
              {c.before_status === null ? ` (${c.status})` : ` (${c.before_status} → ${c.status})`}; entries{" "}
              <span className={rv.mono}>{c.entry_ids.length}</span>
            </li>
          ))}
        </ul>
      )}

      <h4>Failures</h4>
      {failures.length === 0 ? (
        <p className={rv.note}>None added.</p>
      ) : (
        <ul className={rv.problems}>
          {failures.map((f) => (
            <li key={`${String(f.at)}:${f.code}`}>
              {f.code}
              {f.cause === null ? "" : ` (cause: ${f.cause})`} at {f.node_id ?? "study level"}
              {f.detail === "" ? "" : `: ${f.detail}`}
            </li>
          ))}
        </ul>
      )}

      <h4>Regions after this step</h4>
      <RegionStripView state={view.state_after ?? null} coverage={coverage} />
    </section>
  );
}
