import { describe, expect, it } from "vitest";

import { SEED_ID, detail, report } from "../test-fixtures";
import { edgeId } from "./elements";
import { EXPECTED_UNTIL_P0, checkRows, highlightOf, parseLocation, summaryLine } from "./validation";

const ALL_CHECKS = ["I1", "I2", "I3", "I4", "B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8", "B9"];

function rows(graphId: string) {
  return checkRows(report(graphId), detail(graphId).graph);
}

describe("checkRows", () => {
  it.fails("lists every check in order", () => {
    expect(rows(SEED_ID).map((r) => r.check)).toEqual(ALL_CHECKS);
    expect(rows("backbone").every((r) => r.tone === "passed")).toBe(true);
  });

  it.fails("shows the seed's placeholder-cap B5 failure as expected until P0", () => {
    const b5 = rows(SEED_ID).find((r) => r.check === "B5");

    expect(b5?.status).toBe("failed");
    expect(b5?.tone).toBe("expected");
    expect(b5?.label).toBe(EXPECTED_UNTIL_P0);
    expect(b5?.issues.every((i) => i.expected)).toBe(true);
    expect(rows(SEED_ID).filter((r) => r.tone === "failed")).toEqual([]);
  });

  it.fails("shows any other B5 failure as a failure", () => {
    const b5 = rows("b5-cap-too-low").find((r) => r.check === "B5");

    expect(b5?.tone).toBe("failed");
    expect(b5?.issues[0]?.expected).toBe(false);
    expect(b5?.issues[0]?.highlight).toBeNull(); // graph-level
  });

  it.fails("maps an edge failure to its edge", () => {
    const b6 = rows("b6-condition-syntax").find((r) => r.check === "B6");

    expect(b6?.tone).toBe("failed");
    expect(b6?.issues[0]?.highlight).toEqual({
      nodes: [],
      edges: [edgeId("assess_lung_right", "zoom_lung_right", 0)],
    });
  });

  it.fails("maps a node failure to its node", () => {
    const b7 = rows("b7-template-missing").find((r) => r.check === "B7");

    expect(b7?.issues[0]?.highlight).toEqual({ nodes: ["assess_heart"], edges: [] });
  });

  it.fails("shows skipped checks with their reason", () => {
    const skipped = {
      ...report("backbone"),
      checks: report("backbone").checks.map((c) =>
        c.check === "B9" ? { ...c, status: "skipped" as const, skipped_reason: "no vocabulary" } : c,
      ),
    };
    const b9 = checkRows(skipped, detail("backbone").graph).find((r) => r.check === "B9");

    expect(b9?.tone).toBe("skipped");
    expect(b9?.skippedReason).toBe("no vocabulary");
  });
});

describe("locations", () => {
  it.fails("parses node, edge and graph-level locations", () => {
    expect(parseLocation("node:assess_heart")).toEqual({ kind: "node", id: "assess_heart" });
    expect(parseLocation("edge:a->b")).toEqual({ kind: "edge", source: "a", target: "b" });
    expect(parseLocation(null)).toBeNull();
    expect(parseLocation("somewhere")).toBeNull();
  });

  it.fails("highlights nothing for an element the graph does not have", () => {
    const graph = detail("backbone").graph;

    expect(highlightOf("node:not_a_node", graph)).toBeNull();
    expect(highlightOf("edge:start->end", graph)).toBeNull();
  });
});

describe("summaryLine", () => {
  it.fails("names the expected cap failure and the bounds", () => {
    const line = summaryLine(report(SEED_ID));

    expect(line).toContain(EXPECTED_UNTIL_P0);
    expect(summaryLine(report("backbone"))).toContain("All checks passed");
    expect(summaryLine(report("b6-condition-syntax"))).toContain("1 check failed");
  });
});
