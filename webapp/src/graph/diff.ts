// Graph diff (GET /graphs/diff, the viz `graph_diff`) -> one union graph with added,
// removed and changed elements styled as in the viz diff diagram: unchanged elements keep
// their role styling, removed edges are labelled "removed <RELATION>".
import { MarkerType } from "@xyflow/react";
import type { CSSProperties } from "react";

import { edgeId, keyedEdges, toElements, type FlowEdge, type FlowNode } from "./elements";
import { layoutGraph } from "./layout";
import { DIFF_LINK_STYLES, mermaidStyle } from "./styles";
import type { Graph, GraphDiff, GraphNode } from "./types";

export type DiffStatus = "added" | "removed" | "changed";

export interface DiffStatuses {
  nodes: Record<string, DiffStatus>;
  edges: Record<string, DiffStatus>;
}

/** The new graph's nodes and edges plus the removed ones: a removed node right after its
 * predecessor in the old graph, removed edges after the new graph's edges (so each keeps
 * its (source, target, index) key). */
export function unionGraph(old: Graph, next: Graph): Graph {
  const nodes: GraphNode[] = [...next.nodes];
  const present = new Set(next.nodes.map((n) => n.id));
  old.nodes.forEach((node, i) => {
    if (present.has(node.id)) return;
    const before = old.nodes[i - 1]?.id;
    const at = before === undefined ? -1 : nodes.findIndex((n) => n.id === before);
    nodes.splice(at + 1, 0, node);
    present.add(node.id);
  });
  const nextKeys = new Set(keyedEdges(next.edges).map((k) => k.id));
  const removed = keyedEdges(old.edges)
    .filter((k) => !nextKeys.has(k.id))
    .map((k) => k.edge);
  return { ...next, nodes, edges: [...next.edges, ...removed] };
}

export function diffStatuses(diff: GraphDiff): DiffStatuses {
  const nodes: Record<string, DiffStatus> = {};
  for (const n of diff.nodes_added) nodes[n.id] = "added";
  for (const n of diff.nodes_removed) nodes[n.id] = "removed";
  for (const c of diff.nodes_changed) nodes[c.node_id] = "changed";
  const edges: Record<string, DiffStatus> = {};
  for (const e of diff.edges_added) edges[edgeId(e.source, e.target, e.index)] = "added";
  for (const e of diff.edges_removed) edges[edgeId(e.source, e.target, e.index)] = "removed";
  for (const e of diff.edges_changed) edges[edgeId(e.source, e.target, e.index)] = "changed";
  return { nodes, edges };
}

/** SVG stroke style for a diff status (viz LINK_STYLES). */
export function diffEdgeStyle(status: DiffStatus): CSSProperties {
  const m = mermaidStyle(DIFF_LINK_STYLES[status] ?? "");
  const style: CSSProperties = { stroke: m.stroke, strokeWidth: m.strokeWidth };
  if (m.strokeDasharray !== undefined) style.strokeDasharray = m.strokeDasharray;
  return style;
}

/** React Flow elements of the union graph, styled by diff status. */
export function diffElements(
  old: Graph,
  next: Graph,
  diff: GraphDiff,
): { nodes: FlowNode[]; edges: FlowEdge[] } {
  const union = unionGraph(old, next);
  const statuses = diffStatuses(diff);
  const { nodes, edges } = toElements(union, layoutGraph(union));
  return {
    nodes: nodes.map((n) => {
      const status = statuses.nodes[n.id];
      return status === undefined ? n : { ...n, data: { ...n.data, diffStatus: status } };
    }),
    edges: edges.map((e): FlowEdge => {
      const status = statuses.edges[e.id];
      if (status === undefined) return e;
      const style = { ...e.style, ...diffEdgeStyle(status) };
      const label = status === "removed" ? `removed ${e.data?.relation ?? ""}` : e.label;
      const markerEnd = { type: MarkerType.ArrowClosed, color: String(style.stroke) };
      return { ...e, label, style, markerEnd };
    }),
  };
}
