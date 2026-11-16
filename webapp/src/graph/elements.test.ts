import { describe, expect, it } from "vitest";

import { SEED_ID, detail } from "../test-fixtures";
import { edgeId, edgeLabel, toElements } from "./elements";
import { nodeKind } from "./roles";
import { RELATION_COLOURS, edgeStyle } from "./styles";

const seed = detail(SEED_ID).graph;

describe("nodeKind (viz node_kind)", () => {
  it.each([
    ["START", "startend"],
    ["END", "startend"],
    ["DECIDE", "decide"],
    ["ZOOM", "optional"],
    ["SECOND_READ", "optional"],
    ["PROBE", "optional"],
    ["ASSESS_REGION", "mandatory"],
    ["QUALITY_CHECK", "mandatory"],
    ["RECORD", "mandatory"],
    ["VERIFY_EVIDENCE", "mandatory"],
    ["GENERATE_REPORT", "mandatory"],
    ["FINAL_CHECK", "mandatory"],
  ])("%s is %s", (type, kind) => {
    expect(nodeKind({ type })).toBe(kind);
  });
});

describe("toElements on the seed", () => {
  it("has every node exactly once, with its role", () => {
    const { nodes } = toElements(seed);

    expect(nodes.map((n) => n.id)).toEqual(seed.nodes.map((n) => n.id));
    for (const node of nodes) {
      const source = seed.nodes.find((n) => n.id === node.id);
      expect(source).toBeDefined();
      expect(node.data.kind).toBe(nodeKind(source ?? { type: "" }));
      expect(node.data.node).toEqual(source);
      expect(node.type).toBe("graphNode");
    }
  });

  it("labels the second read with its target concepts, as the Markdown render does", () => {
    const { nodes } = toElements(seed);
    const secondRead = nodes.find((n) => n.id === "second_read_heart");

    expect(secondRead?.data.lines).toContain("concepts: CARDIOMEGALY");
  });

  it("has every edge exactly once, keyed like the viz diff", () => {
    const { edges } = toElements(seed);

    expect(edges).toHaveLength(seed.edges.length);
    expect(new Set(edges.map((e) => e.id)).size).toBe(seed.edges.length);
    seed.edges.forEach((edge, i) => {
      const flow = edges[i];
      expect(flow?.id).toBe(edgeId(edge.source, edge.target, 0)); // no parallel edges
      expect([flow?.source, flow?.target]).toEqual([edge.source, edge.target]);
      expect(flow?.data?.number).toBe(i + 1);
      expect(flow?.data?.relation).toBe(edge.relation);
    });
  });

  it("styles edges by relation and marks conditional ones", () => {
    const { edges } = toElements(seed);

    for (const flow of edges) {
      const edge = flow.data?.edge;
      expect(edge).toBeDefined();
      const conditional = edge?.condition != null;
      expect(flow.data?.conditional).toBe(conditional);
      expect(flow.style).toEqual(edgeStyle(edge?.relation ?? "", conditional));
      expect(flow.style?.stroke).toBe(RELATION_COLOURS[edge?.relation ?? ""]);
      expect(flow.style?.strokeDasharray !== undefined).toBe(conditional);
    }
    const relations = new Set(edges.map((e) => e.data?.relation));
    expect(relations).toEqual(new Set(["NEXT", "TRIGGERS", "OPTION"]));
  });

  it("labels every edge with its relation, as the Markdown render does", () => {
    const { edges } = toElements(seed);

    for (const flow of edges) {
      const edge = flow.data?.edge;
      expect(edge).toBeDefined();
      if (edge === undefined) continue;
      expect(flow.label).toBe(edgeLabel(edge, flow.data?.number ?? 0));
      expect(flow.label).toContain(edge.relation);
    }
  });
});

describe("edgeLabel and edgeId", () => {
  it("follows viz edge_label", () => {
    const base = { source: "a", target: "b", relation: "TRIGGERS" };

    expect(edgeLabel(base, 3)).toBe("TRIGGERS E3");
    expect(edgeLabel({ ...base, condition: "x == 1" }, 3)).toBe("TRIGGERS E3: conditional");
  });

  it("keys the n-th edge of a source/target pair", () => {
    expect(edgeId("a", "b", 0)).toBe("a->b#0");
    expect(edgeId("a", "b", 1)).toBe("a->b#1");
  });
});

describe("endpoints that are not nodes", () => {
  it("get a missing-node placeholder, as in viz", () => {
    const graph = {
      ...seed,
      edges: [...seed.edges, { source: "end", target: "nowhere", relation: "NEXT" }],
    };
    const { nodes } = toElements(graph);
    const missing = nodes.filter((n) => n.data.kind === "missing");

    expect(missing.map((n) => n.id)).toEqual(["nowhere"]);
    expect(missing[0]?.data.node).toBeNull();
  });
});
