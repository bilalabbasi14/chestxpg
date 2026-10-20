import { useParams } from "react-router";

import { useApi } from "../api/context";
import { StatusBadge } from "../badges/Badge";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import styles from "../ui/ui.module.css";

export function GraphPage() {
  const { graphId = "" } = useParams();
  const api = useApi();
  const state = useAsync(() => api.graph(graphId), [api, graphId]);
  return (
    <AsyncView state={state}>
      {({ header }) => (
        <section>
          <h2>
            {header.graph_id} <StatusBadge status={header.status} />
          </h2>
          <dl>
            <dt>Parent</dt>
            <dd>{header.parent_id ?? "—"}</dd>
            <dt>Hash</dt>
            <dd className={styles.mono}>{header.sha256}</dd>
            <dt>Vocabulary</dt>
            <dd>{header.vocabulary_version}</dd>
            <dt>Coverage list</dt>
            <dd>{header.coverage_list.join(", ")}</dd>
          </dl>
          <p className={styles.placeholder}>The graph explorer comes in a later step.</p>
        </section>
      )}
    </AsyncView>
  );
}
