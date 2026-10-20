// Deterministic grid layout (decision 0013 amendment). Stub.
import type { Graph } from "./types";

export interface Position {
  x: number;
  y: number;
}

export function layoutGraph(_graph: Graph): Record<string, Position> {
  throw new Error("not implemented");
}
