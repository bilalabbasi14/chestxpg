import { Link } from "react-router";

import { useApi } from "../api/context";
import { BackendBadge } from "../badges/Badge";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import styles from "../ui/ui.module.css";

export function RunsPage() {
  const api = useApi();
  const state = useAsync(() => api.runs(), [api]);
  return (
    <section>
      <h2>Runs</h2>
      <AsyncView state={state}>
        {({ runs }) =>
          runs.length === 0 ? (
            <p>No run folders under the runs directory.</p>
          ) : (
            <table className={styles.table}>
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Backends</th>
                  <th>Graph</th>
                  <th>Arm</th>
                  <th>Split</th>
                  <th>Started</th>
                  <th>Studies</th>
                  <th>Steps</th>
                  <th>Log problems</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.run}>
                    <td>
                      <Link to={`/runs/${encodeURIComponent(r.run)}`}>{r.run}</Link>
                    </td>
                    <td>
                      <BackendBadge kind={r.backend_kind} simulated={r.simulated} />
                    </td>
                    <td>{r.graph_id ?? "—"}</td>
                    <td>{r.arm ?? "—"}</td>
                    <td>{r.split ?? "—"}</td>
                    <td>{r.started_at ?? "—"}</td>
                    <td>{r.n_studies ?? "—"}</td>
                    <td>{r.steps_available ? "yes" : "no"}</td>
                    <td>
                      {r.error != null && <p className={styles.problems}>{r.error}</p>}
                      {r.problems.length > 0 && (
                        <ul className={styles.problems}>
                          {r.problems.map((p) => (
                            <li key={`${p.file}:${String(p.line)}`}>
                              {p.file}:{p.line} {p.message}
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )
        }
      </AsyncView>
    </section>
  );
}
