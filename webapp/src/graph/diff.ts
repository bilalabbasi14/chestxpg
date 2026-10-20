// Graph diff -> union graph and styles. Stub.
import type { Graph, GraphDiff } from "./types";

export type DiffStatus = "added" | "removed" | "changed";

export interface DiffStatuses {
  nodes: Record<string, DiffStatus>;
  edges: Record<string, DiffStatus>;
}

export function unionGraph(_old: Graph, _new: Graph): Graph {
  throw new Error("not implemented");
}

export function diffStatuses(_diff: GraphDiff): DiffStatuses {
  throw new Error("not implemented");
}
