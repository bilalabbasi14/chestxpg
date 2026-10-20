import { describe, expect, it } from "vitest";

import { DIFFS, SEED_ID, VALID_IDS, detail } from "../test-fixtures";
import { unionGraph } from "./diff";
import { layoutGraph } from "./layout";
import { nodeKind } from "./roles";
import type { Graph } from "./types";

function overlaps(positions: Record<string, { x: number; y: number }>): string[] {
  const seen = new Map<string, string>();
  const clashes: string[] = [];
  for (const [id, p] of Object.entries(positions)) {
    const key = `${String(p.x)},${String(p.y)}`;
    const other = seen.get(key);
    if (other !== undefined) {
      clashes.push(`${other} and ${id}`);
    }
    seen.set(key, id);
  }
  return clashes;
}

function endpoints(graph: Graph): Set<string> {
  return new Set([
    ...graph.nodes.map((n) => n.id),
    ...graph.edges.flatMap((e) => [e.source, e.target]),
  ]);
}

describe("layoutGraph", () => {
  it.fails("is deterministic", () => {
    const graph = detail(SEED_ID).graph;

    expect(layoutGraph(graph)).toEqual(layoutGraph(structuredClone(graph)));
  });

  it.fails.each(VALID_IDS)("places every node of %s once, with no overlaps", (graphId) => {
    const graph = detail(graphId).graph;
    const positions = layoutGraph(graph);

    expect(new Set(Object.keys(positions))).toEqual(endpoints(graph));
    expect(overlaps(positions)).toEqual([]);
  });

  it.fails("puts the backbone in one column, top to bottom in graph order", () => {
    const graph = detail(SEED_ID).graph;
    const positions = layoutGraph(graph);
    const backbone = graph.nodes.filter((n) => nodeKind(n) !== "optional");
    const ys = backbone.map((n) => positions[n.id]?.y ?? NaN);

    expect(new Set(backbone.map((n) => positions[n.id]?.x)).size).toBe(1);
    expect(ys).toEqual([...ys].sort((a, b) => a - b));
    expect(new Set(ys).size).toBe(ys.length);
  });

  it.fails("puts each optional check beside the backbone node it starts from", () => {
    const graph = detail(SEED_ID).graph;
    const positions = layoutGraph(graph);
    const backboneX = positions["start"]?.x;

    for (const node of graph.nodes.filter((n) => nodeKind(n) === "optional")) {
      const from = graph.edges.find((e) => e.target === node.id);
      expect(from).toBeDefined();
      expect(positions[node.id]?.y).toBe(positions[from?.source ?? ""]?.y);
      expect(positions[node.id]?.x).toBeGreaterThan(backboneX ?? Infinity);
    }
  });

  it.fails.each(DIFFS.map((d) => [d.new, d] as const))(
    "lays out the union graph of the diff to %s with no overlaps",
    (_name, fixture) => {
      const union = unionGraph(detail(fixture.old).graph, detail(fixture.new).graph);

      expect(overlaps(layoutGraph(union))).toEqual([]);
    },
  );
});
