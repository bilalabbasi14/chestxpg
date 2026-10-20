import { useParams } from "react-router";

import { useApi } from "../api/context";
import { RunView } from "../run/RunView";
import type { StudyList } from "../run/types";
import { AsyncView } from "../ui/AsyncView";
import { useAsync, type AsyncState } from "../ui/useAsync";

const NO_STUDIES: AsyncState<StudyList> = { status: "loading" };

export function RunPage() {
  const { run = "" } = useParams();
  const api = useApi();
  const detail = useAsync(() => api.run(run), [api, run]);
  const meta = useAsync(() => api.meta(), [api]);
  return (
    <AsyncView state={detail}>
      {(d) => <RunView detail={d} meta={meta} studies={NO_STUDIES} />}
    </AsyncView>
  );
}
