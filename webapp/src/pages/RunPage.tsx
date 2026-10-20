import { useParams } from "react-router";

import { useApi } from "../api/context";
import { BackendBadge } from "../badges/Badge";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import styles from "../ui/ui.module.css";

export function RunPage() {
  const { run = "" } = useParams();
  const api = useApi();
  const state = useAsync(() => api.run(run), [api, run]);
  return (
    <AsyncView state={state}>
      {(detail) => (
        <section>
          <h2>
            {detail.run} <BackendBadge kind={detail.backend_kind} simulated={detail.simulated} />
          </h2>
          <dl>
            <dt>Run ID</dt>
            <dd>{detail.manifest.run_id}</dd>
            <dt>Graph</dt>
            <dd>{detail.manifest.graph_id}</dd>
            <dt>Arm / split</dt>
            <dd>
              {detail.manifest.arm} / {detail.manifest.split}
            </dd>
            <dt>Code version</dt>
            <dd className={styles.mono}>{detail.manifest.code_version ?? "—"}</dd>
          </dl>
          <p className={styles.placeholder}>
            The study list and summary dashboard come in a later step.
          </p>
        </section>
      )}
    </AsyncView>
  );
}
