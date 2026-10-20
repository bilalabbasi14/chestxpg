// Node roles, as in the viz renderer (chestxpg.viz.render.node_kind). Stub.

export type NodeKind = "startend" | "decide" | "optional" | "mandatory" | "missing";

export function nodeKind(_node: { type: string }): NodeKind {
  throw new Error("not implemented");
}
