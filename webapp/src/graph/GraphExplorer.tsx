// Stub.
import type { AsyncState } from "../ui/useAsync";
import type { GraphDetail, ValidationReport } from "./types";

export interface GraphExplorerProps {
  detail: GraphDetail;
  validation: AsyncState<ValidationReport>;
}

export function GraphExplorer(_props: GraphExplorerProps): never {
  throw new Error("not implemented");
}
