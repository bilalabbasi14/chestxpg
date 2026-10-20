// Node roles, as in the viz renderer (chestxpg.viz.render.node_kind), so the app and the
// Markdown render draw the same node the same way.

export type NodeKind = "startend" | "decide" | "optional" | "mandatory" | "missing";

// Optional checks (spec §3.2; E1), drawn beside the backbone.
export const OPTIONAL_TYPES: ReadonlySet<string> = new Set(["ZOOM", "SECOND_READ", "PROBE"]);
const ENDPOINT_TYPES: ReadonlySet<string> = new Set(["START", "END"]);

/** The role of a graph node. `missing` is only for edge endpoints that are not nodes. */
export function nodeKind(node: { type: string }): NodeKind {
  if (ENDPOINT_TYPES.has(node.type)) return "startend";
  if (node.type === "DECIDE") return "decide";
  if (OPTIONAL_TYPES.has(node.type)) return "optional";
  return "mandatory";
}
