import { Link } from "react-router";

import { useApi } from "../api/context";
import { StatusBadge } from "../badges/Badge";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import rv from "../ui/reviewer.module.css";

export function GraphsPage() {
  const api = useApi();
  const state = useAsync(() => api.graphs(), [api]);
  return (
    <div className={rv.page}>
      <h1 className={rv.pageTitle}>Graphs</h1>
      <p className={rv.pageSubtitle}>Procedural graph definitions used to guide the report-generation pipeline.</p>
      <AsyncView state={state}>
        {({ graphs }) => (
          <div className={rv.card}>
            <div className={rv.cardHeader}>
              <h2 className={rv.cardTitle}>{graphs.length} graph{graphs.length !== 1 ? "s" : ""}</h2>
            </div>
            <table className={rv.table}>
              <thead>
                <tr>
                  <th>Graph</th>
                  <th>Status</th>
                  <th>Parent</th>
                  <th>Vocabulary</th>
                  <th>Hash</th>
                </tr>
              </thead>
              <tbody>
                {graphs.map((g) => (
                  <tr key={g.graph_id}>
                    <td>
                      <Link to={`/graphs/${encodeURIComponent(g.graph_id)}`} className={rv.link}>
                        {g.graph_id}
                      </Link>
                    </td>
                    <td>
                      <StatusBadge status={g.status} />
                    </td>
                    <td className={rv.mono}>{g.parent_id ?? "—"}</td>
                    <td>{g.vocabulary_version}</td>
                    <td className={rv.truncHash} title={g.sha256}>
                      {g.sha256.slice(0, 12)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </AsyncView>
    </div>
  );
}
