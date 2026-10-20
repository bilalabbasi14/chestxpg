import type { Schemas } from "../api/client";

export type Graph = Schemas["Graph"];
export type GraphNode = Graph["nodes"][number];
export type GraphEdge = Schemas["Edge"];
export type GraphDetail = Schemas["GraphDetail"];
export type GraphHeader = Schemas["GraphHeader"];
export type ValidationReport = Schemas["ValidationReport"];
export type GraphDiff = Schemas["GraphDiff"];

/** What the user selected on the canvas or in the validation panel. */
export type Selection = { kind: "node"; id: string } | { kind: "edge"; id: string };

/** Nodes and edges to emphasise (validation failures). */
export interface Highlight {
  nodes: string[];
  edges: string[];
}
