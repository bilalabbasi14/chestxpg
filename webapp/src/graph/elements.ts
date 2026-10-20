// Graph -> React Flow elements. Stub.
import type { Edge, Node } from "@xyflow/react";

import type { NodeKind } from "./roles";
import type { Graph, GraphEdge, GraphNode } from "./types";

export interface FlowNodeData extends Record<string, unknown> {
  kind: NodeKind;
  lines: string[];
  node: GraphNode | null; // null: an edge endpoint that is not a node
}

export interface FlowEdgeData extends Record<string, unknown> {
  relation: string;
  conditional: boolean;
  number: number; // E<n>, 1-based in graph order, as in the Markdown render
  edge: GraphEdge;
}

export type FlowNode = Node<FlowNodeData, "graphNode">;
export type FlowEdge = Edge<FlowEdgeData>;

export function edgeId(_source: string, _target: string, _index: number): string {
  throw new Error("not implemented");
}

export function edgeLabel(_edge: GraphEdge, _number: number): string {
  throw new Error("not implemented");
}

export function toElements(_graph: Graph): { nodes: FlowNode[]; edges: FlowEdge[] } {
  throw new Error("not implemented");
}
