import { useParams } from "react-router";

import { useApi } from "../api/context";
import { BackendBadge } from "../badges/Badge";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import styles from "../ui/ui.module.css";

export function StudyPage() {
  const { run = "", studyHash = "" } = useParams();
  const api = useApi();
  // the run as well, so its SIMULATED badge is shown with the study (W3)
  const state = useAsync(
    () => Promise.all([api.run(run), api.study(run, studyHash)]),
    [api, run, studyHash],
  );
  return (
    <AsyncView state={state}>
      {([detail, study]) => (
        <section>
          <h2>
            Study <span className={styles.mono}>{study.study_hash.slice(0, 12)}</span>{" "}
            <BackendBadge kind={detail.backend_kind} simulated={detail.simulated} />
          </h2>
          <dl>
            <dt>Run</dt>
            <dd>{detail.run}</dd>
            <dt>Graph</dt>
            <dd>{study.graph_id}</dd>
            <dt>Path steps</dt>
            <dd>{study.path.length}</dd>
          </dl>
          <p className={styles.placeholder}>Study playback comes in a later step.</p>
        </section>
      )}
    </AsyncView>
  );
}
