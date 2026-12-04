import { Link } from "react-router";

import { useApi } from "../api/context";
import { BackendBadge } from "../badges/Badge";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import rv from "../ui/reviewer.module.css";

export function RunsPage() {
  const api = useApi();
  const state = useAsync(() => api.runs(), [api]);
  return (
    <div className={rv.page}>
      <h1 className={rv.pageTitle}>Runs</h1>
      <p className={rv.pageSubtitle}>Experiment runs with study results, process measures and log diagnostics.</p>
      <AsyncView state={state}>
        {({ runs }) =>
          runs.length === 0 ? (
            <p className={rv.empty}>No run folders under the runs directory.</p>
          ) : (
            <div className={rv.card}>
              <div className={rv.cardHeader}>
                <h2 className={rv.cardTitle}>{runs.length} run{runs.length !== 1 ? "s" : ""}</h2>
              </div>
              <table className={rv.table}>
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Backend</th>
                    <th>Graph</th>
                    <th>Arm</th>
                    <th>Split</th>
                    <th>Started</th>
                    <th>Studies</th>
                    <th>Steps</th>
                    <th>Problems</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.run}>
                      <td>
                        <Link to={`/runs/${encodeURIComponent(r.run)}`} className={rv.link}>
                          {r.run}
                        </Link>
                      </td>
                      <td>
                        <BackendBadge kind={r.backend_kind} simulated={r.simulated} />
                      </td>
                      <td className={rv.mono}>{r.graph_id ?? "—"}</td>
                      <td>
                        {r.arm != null ? (
                          <span className={`${rv.pill ?? ""} ${rv.pillBlue ?? ""}`}>{r.arm}</span>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td>{r.split ?? "—"}</td>
                      <td>{r.started_at ?? "—"}</td>
                      <td>{r.n_studies ?? "—"}</td>
                      <td>
                        {r.steps_available ? (
                          <span className={`${rv.pill ?? ""} ${rv.pillSuccess ?? ""}`}>yes</span>
                        ) : (
                          <span className={`${rv.pill ?? ""} ${rv.pillNeutral ?? ""}`}>no</span>
                        )}
                      </td>
                      <td>
                        {r.error != null && <p className={rv.problems}>{r.error}</p>}
                        {r.problems.length > 0 && (
                          <ul className={rv.problems}>
                            {r.problems.map((p) => (
                              <li key={`${p.file}:${String(p.line)}`}>
                                <span className={rv.mono}>
                                  {p.file}:{p.line}
                                </span>{" "}
                                {p.message}
                              </li>
                            ))}
                          </ul>
                        )}
                        {r.error == null && r.problems.length === 0 && (
                          <span className={`${rv.pill ?? ""} ${rv.pillSuccess ?? ""}`}>clean</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </AsyncView>
    </div>
  );
}
