import {
  Background,
  Controls,
  ReactFlow,
  type NodeTypes,
  type ReactFlowInstance,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useEffect, useMemo, useState } from "react";

import type { FlowEdge, FlowNode } from "./elements";
import styles from "./graph.module.css";
import { GraphNodeView } from "./GraphNodeView";
import { HIGHLIGHT_COLOUR, SELECTED_COLOUR } from "./styles";
import type { Highlight, Selection } from "./types";

const NODE_TYPES: NodeTypes = { graphNode: GraphNodeView };
// Server rendering (and the first paint) needs a size; the container sets the real one.
const SSR_SIZE = { width: 1200, height: 800 };

export interface GraphCanvasProps {
  nodes: FlowNode[];
  edges: FlowEdge[];
  selection?: Selection | null;
  highlight?: Highlight | null;
  /** Study playback: the node of the step being shown, emphasised above the highlight. */
  current?: string | null;
  onSelect?: (selection: Selection | null) => void;
}

/** A read-only React Flow canvas: pan, zoom, fit-to-view; clicking selects. Selected and
 * highlighted elements are emphasised; a highlight is brought into view. */
export function GraphCanvas({
  nodes,
  edges,
  selection = null,
  highlight = null,
  current = null,
  onSelect,
}: GraphCanvasProps) {
  const [flow, setFlow] = useState<ReactFlowInstance<FlowNode, FlowEdge> | null>(null);

  const shownNodes = useMemo(
    () =>
      nodes.map((n) => ({
        ...n,
        data: {
          ...n.data,
          selected: selection?.kind === "node" && selection.id === n.id,
          highlighted: highlight?.nodes.includes(n.id) === true,
          current: current === n.id,
        },
      })),
    [nodes, selection, highlight, current],
  );
  const shownEdges = useMemo(
    () =>
      edges.map((e) => {
        const highlighted = highlight?.edges.includes(e.id) === true;
        const selected = selection?.kind === "edge" && selection.id === e.id;
        if (!highlighted && !selected) return e;
        const stroke = highlighted ? HIGHLIGHT_COLOUR : SELECTED_COLOUR;
        return { ...e, style: { ...e.style, stroke, strokeWidth: 3 }, zIndex: 1 };
      }),
    [edges, selection, highlight],
  );

  useEffect(() => {
    if (flow === null || highlight === null) return;
    const ids = new Set(highlight.nodes);
    for (const edge of edges.filter((e) => highlight.edges.includes(e.id))) {
      ids.add(edge.source);
      ids.add(edge.target);
    }
    if (ids.size > 0) {
      void flow.fitView({ nodes: [...ids].map((id) => ({ id })), duration: 300, padding: 0.6 });
    }
  }, [flow, highlight, edges]);

  return (
    <div className={styles.canvas}>
      <ReactFlow<FlowNode, FlowEdge>
        nodes={shownNodes}
        edges={shownEdges}
        nodeTypes={NODE_TYPES}
        width={SSR_SIZE.width}
        height={SSR_SIZE.height}
        fitView
        fitViewOptions={{ padding: 0.15, maxZoom: 1 }}
        minZoom={0.25}
        maxZoom={2}
        nodesDraggable
        nodesConnectable={false}
        elementsSelectable
        onInit={setFlow}
        onNodeClick={(_, node) => onSelect?.({ kind: "node", id: node.id })}
        onEdgeClick={(_, edge) => onSelect?.({ kind: "edge", id: edge.id })}
        onPaneClick={() => onSelect?.(null)}
        proOptions={{ hideAttribution: true }}
      >
        <Controls showInteractive={false} />
        <Background gap={24} size={1} color="var(--color-gray-200)" />
      </ReactFlow>
    </div>
  );
}
