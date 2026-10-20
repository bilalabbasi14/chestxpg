import { useParams } from "react-router";

import { useApi } from "../api/context";
import type { RunDetail } from "../run/types";
import { StudyView } from "../study/StudyView";
import type { StudyRecord, StudySteps } from "../study/types";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";

function StudyLoaded({
  detail,
  study,
  steps,
}: {
  detail: RunDetail;
  study: StudyRecord;
  steps: StudySteps;
}) {
  const api = useApi();
  const graph = useAsync(() => api.graph(study.graph_id), [api, study.graph_id]);
  return <StudyView detail={detail} study={study} steps={steps} graph={graph} />;
}

export function StudyPage() {
  const { run = "", studyHash = "" } = useParams();
  const api = useApi();
  // the run as well: its SIMULATED badge is shown with the study (W3), and its summary
  // classifies conflict types as advisory or resolved (decision 0011)
  const state = useAsync(
    () => Promise.all([api.run(run), api.study(run, studyHash), api.steps(run, studyHash)]),
    [api, run, studyHash],
  );
  return (
    <AsyncView state={state}>
      {([detail, study, steps]) => <StudyLoaded detail={detail} study={study} steps={steps} />}
    </AsyncView>
  );
}
