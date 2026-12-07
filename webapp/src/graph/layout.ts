// Deterministic grid layout (decision 0013 amendment). React Flow does not lay graphs out;
// the spec fixes their shape (§4.4: one backbone chain, optional checks off it), so:
// - the backbone (every non-optional node) is one column, top to bottom in graph order,
//   like the Markdown render;
// - an optional check sits in the row of the first backbone node with an edge into it, in
//   columns 1, 2, ... to the right, in node order;
// - anything else (an optional node reached only from another optional node, an edge
//   endpoint that is not a node) goes in one extra column, a row each.
// Every element gets its own grid cell, so positions never overlap, and the same graph
// always gives the same positions.
import { nodeKind } from "./roles";
import type { Graph } from "./types";

export const NODE_WIDTH = 280;
export const NODE_HEIGHT = 100;
export const COLUMN_GAP = 360;
export const ROW_GAP = 150;

export interface Position {
  x: number;
  y: number;
}

/** Node IDs in graph order (first occurrence), then edge endpoints that are not nodes. */
export function elementIds(graph: Graph): { nodes: string[]; missing: string[] } {
  const nodes = [...new Set(graph.nodes.map((n) => n.id))];
  const known = new Set(nodes);
  const missing = [
    ...new Set(graph.edges.flatMap((e) => [e.source, e.target]).filter((id) => !known.has(id))),
  ];
  return { nodes, missing };
}

export function layoutGraph(graph: Graph): Record<string, Position> {
  const { nodes, missing } = elementIds(graph);
  const types = new Map<string, string>();
  for (const node of graph.nodes) {
    if (!types.has(node.id)) types.set(node.id, node.type);
  }
  const optional = (id: string) => nodeKind({ type: types.get(id) ?? "" }) === "optional";

  const cells = new Map<string, [number, number]>(); // id -> [column, row]
  const backboneRow = new Map<string, number>();
  nodes
    .filter((id) => !optional(id))
    .forEach((id, row) => {
      backboneRow.set(id, row);
      cells.set(id, [0, row]);
    });

  const usedColumns = new Map<number, number>(); // row -> last column used
  const loose: string[] = [];
  for (const id of nodes.filter(optional)) {
    const from = graph.edges.find((e) => e.target === id && backboneRow.has(e.source));
    const row = from === undefined ? undefined : backboneRow.get(from.source);
    if (row === undefined) {
      loose.push(id);
      continue;
    }
    const column = (usedColumns.get(row) ?? 0) + 1;
    usedColumns.set(row, column);
    cells.set(id, [column, row]);
  }
  loose.push(...missing);
  const looseColumn = Math.max(0, ...usedColumns.values()) + 1;
  loose.forEach((id, row) => cells.set(id, [looseColumn, row]));

  const positions: Record<string, Position> = {};
  for (const [id, [column, row]] of cells) {
    positions[id] = { x: column * COLUMN_GAP, y: row * ROW_GAP };
  }
  return positions;
}
