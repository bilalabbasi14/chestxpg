// Node, edge and diff styles. The node-kind and diff colours are the viz renderer's
// (chestxpg.viz.render.CLASS_STYLES, chestxpg.viz.diff.STATUS_STYLES / LINK_STYLES), in
// the same Mermaid style syntax, so the app and the Markdown render look alike; a test
// compares them with the exported tables (src/test-fixtures/viz_styles.json).
import type { CSSProperties } from "react";

import type { NodeKind } from "./roles";

export const NODE_KIND_STYLES: Record<NodeKind, string> = {
  startend: "fill:#e5e7eb,stroke:#374151",
  mandatory: "fill:#dbeafe,stroke:#1e3a8a",
  decide: "fill:#fef3c7,stroke:#92400e",
  optional: "fill:#dcfce7,stroke:#166534,stroke-dasharray:4 3",
  missing: "fill:#fee2e2,stroke:#991b1b,stroke-dasharray:2 2",
};

export const DIFF_STATUS_STYLES: Record<string, string> = {
  added: "fill:#bbf7d0,stroke:#15803d,stroke-width:2px",
  removed: "fill:#fecaca,stroke:#b91c1c,stroke-dasharray:4 3",
  changed: "fill:#fde68a,stroke:#b45309,stroke-width:2px",
};

export const DIFF_LINK_STYLES: Record<string, string> = {
  added: "stroke:#15803d,stroke-width:3px",
  removed: "stroke:#b91c1c,stroke-width:2px,stroke-dasharray:4 3",
  changed: "stroke:#b45309,stroke-width:3px",
};

// Relation colours (the Markdown render tells relations apart by label only). Every edge
// label still names its relation, so colour is never the only signal.
export const RELATION_COLOURS: Record<string, string> = {
  NEXT: "#374151",
  TRIGGERS: "#166534",
  OPTION: "#92400e",
};
const UNKNOWN_RELATION_COLOUR = "#6b7280";
const CONDITIONAL_DASH = "6 4";

// Selection and validation emphasis (the trace overlay's red, viz VISITED_NODE_STYLE).
export const SELECTED_COLOUR = "#2563eb";
export const HIGHLIGHT_COLOUR = "#dc2626";
// Study playback: the node of the step being shown.
export const CURRENT_COLOUR = "#7c3aed";

export interface MermaidStyle {
  fill?: string;
  stroke?: string;
  strokeWidth?: string;
  strokeDasharray?: string;
}

const MERMAID_KEYS: Record<string, keyof MermaidStyle> = {
  fill: "fill",
  stroke: "stroke",
  "stroke-width": "strokeWidth",
  "stroke-dasharray": "strokeDasharray",
};

/** A Mermaid `classDef` / `linkStyle` body, e.g. "fill:#dbeafe,stroke:#1e3a8a". */
export function mermaidStyle(style: string): MermaidStyle {
  const out: MermaidStyle = {};
  for (const part of style.split(",")) {
    const [key = "", value = ""] = part.split(":");
    const name = MERMAID_KEYS[key.trim()];
    if (name !== undefined) out[name] = value.trim();
  }
  return out;
}

/** Box CSS for a Mermaid node style: fill, border colour, width and dashing. */
export function boxStyle(style: string): CSSProperties {
  const m = mermaidStyle(style);
  return {
    background: m.fill,
    borderColor: m.stroke,
    borderWidth: m.strokeWidth ?? "1px",
    borderStyle: m.strokeDasharray === undefined ? "solid" : "dashed",
  };
}

export function nodeStyle(kind: NodeKind): CSSProperties {
  return boxStyle(NODE_KIND_STYLES[kind]);
}

export function edgeStyle(relation: string, conditional: boolean): CSSProperties {
  const style: CSSProperties = {
    stroke: RELATION_COLOURS[relation] ?? UNKNOWN_RELATION_COLOUR,
    strokeWidth: 1.5,
  };
  if (conditional) style.strokeDasharray = CONDITIONAL_DASH;
  return style;
}
