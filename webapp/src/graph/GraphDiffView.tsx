// Stub.
import type { GraphDetail, GraphDiff } from "./types";

export interface GraphDiffViewProps {
  old: GraphDetail;
  new: GraphDetail;
  diff: GraphDiff;
}

export function GraphDiffView(_props: GraphDiffViewProps): never {
  throw new Error("not implemented");
}
