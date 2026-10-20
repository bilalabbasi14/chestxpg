import { describe, expect, it } from "vitest";

import { VIZ_STYLES } from "../test-fixtures";
import {
  DIFF_LINK_STYLES,
  DIFF_STATUS_STYLES,
  NODE_KIND_STYLES,
  RELATION_COLOURS,
  edgeStyle,
  mermaidStyle,
  nodeStyle,
} from "./styles";

describe("styles match the viz renderer (exported viz_styles.json)", () => {
  it.fails("node kinds", () => {
    expect(NODE_KIND_STYLES).toEqual(VIZ_STYLES.node_kinds);
  });

  it.fails("diff statuses and links", () => {
    expect(DIFF_STATUS_STYLES).toEqual(VIZ_STYLES.diff_statuses);
    expect(DIFF_LINK_STYLES).toEqual(VIZ_STYLES.diff_links);
  });
});

describe("style conversion", () => {
  it.fails("reads a Mermaid style string", () => {
    expect(mermaidStyle("fill:#dcfce7,stroke:#166534,stroke-dasharray:4 3")).toEqual({
      fill: "#dcfce7",
      stroke: "#166534",
      strokeDasharray: "4 3",
    });
    expect(mermaidStyle("stroke:#15803d,stroke-width:3px")).toEqual({
      stroke: "#15803d",
      strokeWidth: "3px",
    });
  });

  it.fails("gives node CSS from the kind's viz style", () => {
    expect(nodeStyle("decide")).toMatchObject({ background: "#fef3c7", borderColor: "#92400e" });
    expect(nodeStyle("optional")).toMatchObject({ borderStyle: "dashed" });
    expect(nodeStyle("mandatory")).toMatchObject({ borderStyle: "solid" });
  });

  it.fails("colours edges by relation and dashes conditional ones", () => {
    expect(RELATION_COLOURS).toEqual({ NEXT: "#374151", TRIGGERS: "#166534", OPTION: "#92400e" });
    expect(edgeStyle("NEXT", false).strokeDasharray).toBeUndefined();
    expect(edgeStyle("OPTION", true)).toMatchObject({ stroke: "#92400e", strokeDasharray: "6 4" });
    expect(edgeStyle("SOMETHING", false).stroke).toBe("#6b7280"); // unknown relation: grey
  });
});
