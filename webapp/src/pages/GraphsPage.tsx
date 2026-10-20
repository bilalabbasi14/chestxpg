import { Link } from "react-router";

import { useApi } from "../api/context";
import { StatusBadge } from "../badges/Badge";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import styles from "../ui/ui.module.css";

export function GraphsPage() {
  const api = useApi();
  const state = useAsync(() => api.graphs(), [api]);
  return (
    <section>
      <h2>Graphs</h2>
      <AsyncView state={state}>
        {({ graphs }) => (
          <table className={styles.table}>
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
                    <Link to={`/graphs/${encodeURIComponent(g.graph_id)}`}>{g.graph_id}</Link>
                  </td>
                  <td>
                    <StatusBadge status={g.status} /> {g.status}
                  </td>
                  <td>{g.parent_id ?? "—"}</td>
                  <td>{g.vocabulary_version}</td>
                  <td className={styles.mono}>{g.sha256.slice(0, 12)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </AsyncView>
    </section>
  );
}
