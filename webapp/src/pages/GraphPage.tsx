import { useParams } from "react-router";

import { useApi } from "../api/context";
import { GraphExplorer } from "../graph/GraphExplorer";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";

export function GraphPage() {
  const { graphId = "" } = useParams();
  const api = useApi();
  const detail = useAsync(() => api.graph(graphId), [api, graphId]);
  // loaded on its own, so the graph shows while validation runs
  const validation = useAsync(() => api.validation(graphId), [api, graphId]);
  return (
    <AsyncView state={detail}>
      {(data) => <GraphExplorer detail={data} validation={validation} />}
    </AsyncView>
  );
}
