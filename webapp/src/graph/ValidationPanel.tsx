import { AsyncView } from "../ui/AsyncView";
import type { AsyncState } from "../ui/useAsync";
import styles from "./validation.module.css";
import { checkRows, summaryLine, type IssueRow } from "./validation";
import type { Graph, Highlight, ValidationReport } from "./types";

export interface ValidationPanelProps {
  graph: Graph;
  validation: AsyncState<ValidationReport>;
  active: Highlight | null;
  onPick: (highlight: Highlight | null) => void;
}

/** Every check I1–I4, B1–B9 with its state; a failure at a node or an edge selects it. */
export function ValidationPanel({ graph, validation, active, onPick }: ValidationPanelProps) {
  return (
    <section className={styles.panel} aria-label="validation">
      <h3>Validation</h3>
      <AsyncView state={validation}>
        {(report) => (
          <>
            <p className={styles.summary}>{summaryLine(report)}</p>
            <p className={styles.bounds}>
              Worst-case calls {report.worst_case_calls ?? "not computable"} · reserve at START{" "}
              {report.reserve_at_start ?? "not computable"} · call cap {String(report.call_cap)}.{" "}
              {report.note}
            </p>
            <ul className={styles.checks}>
              {checkRows(report, graph).map((row) => (
                <li key={row.check} className={styles[row.tone]}>
                  <span className={styles.check}>{row.check}</span>{" "}
                  <span className={styles.label}>{row.label}</span>
                  {row.skippedReason !== null && (
                    <span className={styles.reason}> ({row.skippedReason})</span>
                  )}
                  {row.issues.length > 0 && (
                    <ul className={styles.issues}>
                      {row.issues.map((issue, i) => (
                        <Issue key={i} issue={issue} active={active} onPick={onPick} />
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          </>
        )}
      </AsyncView>
    </section>
  );
}

function Issue({
  issue,
  active,
  onPick,
}: {
  issue: IssueRow;
  active: Highlight | null;
  onPick: (highlight: Highlight | null) => void;
}) {
  const where = issue.location ?? "graph";
  const text = (
    <>
      <span className={styles.location}>{where}</span> {issue.message}
    </>
  );
  if (issue.highlight === null) {
    return <li>{text}</li>;
  }
  const isActive = active !== null && sameHighlight(active, issue.highlight);
  return (
    <li>
      <a
        href={`#${where}`}
        className={isActive ? styles.active : undefined}
        onClick={(event) => {
          event.preventDefault();
          onPick(isActive ? null : issue.highlight);
        }}
      >
        {text}
      </a>
    </li>
  );
}

function sameHighlight(a: Highlight, b: Highlight): boolean {
  return a.nodes.join("\n") === b.nodes.join("\n") && a.edges.join("\n") === b.edges.join("\n");
}
