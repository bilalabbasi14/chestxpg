import { useParams } from "react-router";

import { useApi } from "../api/context";
import { RunView } from "../run/RunView";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";

export function RunPage() {
  const { run = "" } = useParams();
  const api = useApi();
  const detail = useAsync(() => api.run(run), [api, run]);
  const meta = useAsync(() => api.meta(), [api]);
  const studies = useAsync(() => api.studies(run), [api, run]);
  return (
    <AsyncView state={detail}>
      {(d) => <RunView detail={d} meta={meta} studies={studies} />}
    </AsyncView>
  );
}
