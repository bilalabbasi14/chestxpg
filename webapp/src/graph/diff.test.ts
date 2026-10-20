import { describe, expect, it } from "vitest";

import { DIFFS, detail, type DiffFixture } from "../test-fixtures";
import { diffStatuses, unionGraph } from "./diff";
import { edgeId } from "./elements";

function fixture(newId: string): DiffFixture {
  const found = DIFFS.find((d) => d.new === newId);
  if (found === undefined) {
    throw new Error(`no diff fixture to ${newId}`);
  }
  return found;
}

describe("diffStatuses (viz diff test pairs)", () => {
  it.fails("switched variant: one changed node, nothing else", () => {
    const s = diffStatuses(fixture("verifier-v2").diff);

    expect(s.nodes).toEqual({ verify: "changed" });
    expect(s.edges).toEqual({});
  });

  it.fails("merged lungs: removed nodes, a changed node, added and removed edges", () => {
    const s = diffStatuses(fixture("merged-lungs").diff);

    expect(s.nodes).toMatchObject({
      assess_lung_left: "removed",
      decide_lung_left: "removed",
      assess_lung_right: "changed",
    });
    expect(Object.values(s.edges).filter((v) => v === "removed")).toHaveLength(3);
    expect(Object.values(s.edges).filter((v) => v === "added")).toHaveLength(1);
  });

  it.fails("reordered regions: edges added and removed, no node changes", () => {
    const s = diffStatuses(fixture("reordered-regions").diff);

    expect(s.nodes).toEqual({});
    expect(s.edges[edgeId("quality", "assess_heart", 0)]).toBe("added");
    expect(s.edges[edgeId("quality", "assess_lung_right", 0)]).toBe("removed");
  });

  it.fails("added loop: added nodes and edges", () => {
    const s = diffStatuses(fixture("decide-zoom-record-loop").diff);

    expect(s.nodes).toMatchObject({ zoom_pleura_left: "added", record_pleura_left: "added" });
    expect(s.edges[edgeId("decide_pleura", "zoom_pleura_left", 0)]).toBe("added");
  });

  it.fails("edge text change: one changed edge", () => {
    const { diff } = fixture("backbone-guidance-changed");
    const s = diffStatuses(diff);
    const changed = diff.edges_changed[0];

    expect(s.nodes).toEqual({});
    expect(s.edges).toEqual({
      [edgeId(changed?.source ?? "", changed?.target ?? "", changed?.index ?? 0)]: "changed",
    });
  });
});

describe("unionGraph", () => {
  it.fails.each(DIFFS.map((d) => [d.new, d] as const))(
    "holds every node and edge of both graphs (%s)",
    (_name, { old, new: newId }) => {
      const a = detail(old).graph;
      const b = detail(newId).graph;
      const union = unionGraph(a, b);
      const ids = new Set(union.nodes.map((n) => n.id));

      for (const node of [...a.nodes, ...b.nodes]) {
        expect(ids.has(node.id)).toBe(true);
      }
      expect(union.nodes).toHaveLength(ids.size);
      const pairs = new Set(union.edges.map((e) => `${e.source}->${e.target}`));
      for (const edge of [...a.edges, ...b.edges]) {
        expect(pairs.has(`${edge.source}->${edge.target}`)).toBe(true);
      }
    },
  );

  it.fails("keeps a removed node after its old predecessor", () => {
    const union = unionGraph(detail("backbone").graph, detail("merged-lungs").graph);
    const order = union.nodes.map((n) => n.id);

    expect(order.indexOf("assess_lung_left")).toBe(order.indexOf("decide_lung_right") + 1);
  });
});
