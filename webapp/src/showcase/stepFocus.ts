// Which part of the image a playback step looks at (decision 0013 amendment 2026-12-08).
import type { GraphNode } from "../graph/types";

export type CropView = "full" | "left" | "right";

const REGIONS = [
  "airway_mediastinum",
  "lung_right",
  "lung_left",
  "pleura",
  "heart",
  "bones_soft_tissue",
  "devices",
];

// The graph's crop input names (spec §3.1, §3.2): named by patient side.
const CROP_VIEWS: Readonly<Record<string, CropView>> = {
  "crop:left": "left",
  "crop:right": "right",
};

/** The region a step's node works on, from its id (assess_<region>, decide_<region>). */
export function regionForStep(nodeId: string | null | undefined): string | null {
  if (nodeId == null) return null;
  const lower = nodeId.toLowerCase();
  return REGIONS.find((r) => lower.includes(r)) ?? null;
}

/**
 * The image a step's node reads: a ZOOM node's hemithorax crop (its `crop` in the graph),
 * else the full image. Without the graph, a zoom node's id (zoom_<concept>_<side>) gives the
 * side.
 */
export function cropForStep(
  nodeId: string | null | undefined,
  nodes?: readonly GraphNode[],
): CropView {
  if (nodeId == null) return "full";
  if (nodes !== undefined) {
    const node = nodes.find((n) => n.id === nodeId);
    if (node === undefined || !("crop" in node)) return "full";
    return CROP_VIEWS[node.crop] ?? "full";
  }
  const side = /^zoom_.+_(left|right)$/.exec(nodeId.toLowerCase())?.[1];
  return side === "left" || side === "right" ? side : "full";
}
