// Node, edge and diff styles. Stub.
import type { CSSProperties } from "react";

import type { NodeKind } from "./roles";

export const NODE_KIND_STYLES: Record<string, string> = {};
export const DIFF_STATUS_STYLES: Record<string, string> = {};
export const DIFF_LINK_STYLES: Record<string, string> = {};
export const RELATION_COLOURS: Record<string, string> = {};

export interface MermaidStyle {
  fill?: string;
  stroke?: string;
  strokeWidth?: string;
  strokeDasharray?: string;
}

export function mermaidStyle(_style: string): MermaidStyle {
  throw new Error("not implemented");
}

export function nodeStyle(_kind: NodeKind): CSSProperties {
  throw new Error("not implemented");
}

export function edgeStyle(_relation: string, _conditional: boolean): CSSProperties {
  throw new Error("not implemented");
}
