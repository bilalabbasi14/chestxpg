// Graph -> React Flow elements. Labels follow the viz renderer: a node shows its ID, type
// and the same label fields; an edge is "RELATION E<n>" (": conditional" when it has a
// condition), numbered in graph order like the Markdown edge table.
import { MarkerType, Position as Side, type Edge, type Node, type NodeHandle } from "@xyflow/react";

import { NODE_HEIGHT, NODE_WIDTH, elementIds, layoutGraph, type Position } from "./layout";
import { nodeKind, type NodeKind } from "./roles";
import { edgeStyle } from "./styles";
import type { Graph, GraphEdge, GraphNode } from "./types";

export interface FlowNodeData extends Record<string, unknown> {
  kind: NodeKind;
  lines: string[];
  node: GraphNode | null; // null: an edge endpoint that is not a node
  diffStatus?: "added" | "removed" | "changed"; // set on the diff page only
  current?: boolean; // study playback: the node of the step being shown
}

export interface FlowEdgeData extends Record<string, unknown> {
  relation: string;
  conditional: boolean;
  number: number; // E<n>, 1-based in graph order, as in the Markdown render
  edge: GraphEdge;
}

export type FlowNode = Node<FlowNodeData, "graphNode">;
export type FlowEdge = Edge<FlowEdgeData>;

// Handle positions known up front (top in, bottom out, as GraphNodeView draws them), so
// edges are drawn before the browser measures anything, and in server rendering.
const HANDLES: NodeHandle[] = [
  { type: "target", position: Side.Top, x: NODE_WIDTH / 2, y: 0, width: 1, height: 1 },
  { type: "source", position: Side.Bottom, x: NODE_WIDTH / 2, y: NODE_HEIGHT, width: 1, height: 1 },
];

// Node fields shown on the canvas (viz LABEL_FIELDS); the side panel shows all of them.
const LABEL_FIELDS = ["covers", "input", "variant", "crop", "concept", "concepts", "k"];

/** The key of the `index`-th edge from `source` to `target` (the viz diff's edge key). */
export function edgeId(source: string, target: string, index: number): string {
  return `${source}->${target}#${String(index)}`;
}

export function edgeLabel(edge: GraphEdge, number: number): string {
  const conditional = edge.condition ? ": conditional" : "";
  return `${edge.relation} E${String(number)}${conditional}`;
}

/** Each edge with its key, number (E<n>) and index among edges of the same pair. */
export function keyedEdges(
  edges: GraphEdge[],
): { edge: GraphEdge; id: string; number: number; index: number }[] {
  const seen = new Map<string, number>();
  return edges.map((edge, i) => {
    const pair = `${edge.source}->${edge.target}`;
    const index = seen.get(pair) ?? 0;
    seen.set(pair, index + 1);
    return { edge, id: edgeId(edge.source, edge.target, index), number: i + 1, index };
  });
}

/** Every field of a node except id and type, in model order (viz node_fields). */
export function nodeFields(node: GraphNode): [string, unknown][] {
  return Object.entries(node).filter(([name]) => name !== "id" && name !== "type");
}

function labelLines(node: GraphNode): string[] {
  const fields = new Map(nodeFields(node));
  const lines = [node.id, node.type];
  for (const name of LABEL_FIELDS) {
    if (fields.has(name)) {
      const value = fields.get(name);
      const shown = Array.isArray(value) ? value.map(String).join(", ") : String(value);
      lines.push(`${name}: ${shown}`);
    }
  }
  return lines;
}

export function toElements(
  graph: Graph,
  positions: Record<string, Position> = layoutGraph(graph),
): { nodes: FlowNode[]; edges: FlowEdge[] } {
  const { nodes: ids, missing } = elementIds(graph);
  const first = new Map<string, GraphNode>();
  for (const node of graph.nodes) {
    if (!first.has(node.id)) first.set(node.id, node);
  }
  const flowNode = (id: string, data: FlowNodeData): FlowNode => ({
    id,
    type: "graphNode",
    position: positions[id] ?? { x: 0, y: 0 },
    data,
    width: NODE_WIDTH,
    height: NODE_HEIGHT,
    handles: HANDLES,
  });
  const nodes = [
    ...ids.map((id) => {
      const node = first.get(id);
      if (node === undefined) throw new Error(`node ${id} vanished`);
      return flowNode(id, { kind: nodeKind(node), lines: labelLines(node), node });
    }),
    ...missing.map((id) =>
      flowNode(id, { kind: "missing", lines: ["missing node", id], node: null }),
    ),
  ];
  const edges = keyedEdges(graph.edges).map(({ edge, id, number }): FlowEdge => {
    const conditional = edge.condition != null;
    const style = edgeStyle(edge.relation, conditional);
    return {
      id,
      source: edge.source,
      target: edge.target,
      label: edgeLabel(edge, number),
      data: { relation: edge.relation, conditional, number, edge },
      style,
      markerEnd: { type: MarkerType.ArrowClosed, color: String(style.stroke) },
    };
  });
  return { nodes, edges };
}
