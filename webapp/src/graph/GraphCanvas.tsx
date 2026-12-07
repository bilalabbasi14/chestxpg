import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  type NodeTypes,
  type ReactFlowInstance,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useEffect, useMemo, useRef, useState } from "react";

import { NODE_HEIGHT, NODE_WIDTH } from "./layout";
import type { FlowEdge, FlowNode } from "./elements";
import styles from "./graph.module.css";
import { GraphNodeView } from "./GraphNodeView";
import { HIGHLIGHT_COLOUR, SELECTED_COLOUR } from "./styles";
import type { Highlight, Selection } from "./types";

const NODE_TYPES: NodeTypes = { graphNode: GraphNodeView };
const SSR_SIZE = { width: 1200, height: 800 };

const INITIAL_ZOOM = 0.65;

export interface GraphCanvasProps {
  nodes: FlowNode[];
  edges: FlowEdge[];
  selection?: Selection | null;
  highlight?: Highlight | null;
  current?: string | null;
  onSelect?: (selection: Selection | null) => void;
}

export function GraphCanvas({
  nodes,
  edges,
  selection = null,
  highlight = null,
  current = null,
  onSelect,
}: GraphCanvasProps) {
  const [flow, setFlow] = useState<ReactFlowInstance<FlowNode, FlowEdge> | null>(null);
  const initialised = useRef(false);
  const prevCurrent = useRef<string | null>(null);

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
        const isAnimated = highlighted || selected;
        if (!isAnimated) return { ...e, animated: false };
        const stroke = highlighted ? HIGHLIGHT_COLOUR : SELECTED_COLOUR;
        return {
          ...e,
          style: { ...e.style, stroke, strokeWidth: 3 },
          animated: true,
          zIndex: 1,
        };
      }),
    [edges, selection, highlight],
  );

  useEffect(() => {
    if (flow === null || initialised.current) return;
    initialised.current = true;
    const first = nodes[0];
    if (first !== undefined) {
      const x = first.position.x + NODE_WIDTH / 2;
      const y = first.position.y + NODE_HEIGHT / 2;
      void flow.setCenter(x, y, { zoom: INITIAL_ZOOM, duration: 0 });
    }
  }, [flow, nodes]);

  useEffect(() => {
    if (flow === null || current === null || current === prevCurrent.current) return;
    prevCurrent.current = current;
    const node = nodes.find((n) => n.id === current);
    if (node !== undefined) {
      const x = node.position.x + NODE_WIDTH / 2;
      const y = node.position.y + NODE_HEIGHT / 2;
      void flow.setCenter(x, y, { zoom: INITIAL_ZOOM, duration: 400 });
    }
  }, [flow, current, nodes]);

  useEffect(() => {
    if (flow === null || highlight === null) return;
    const ids = new Set(highlight.nodes);
    for (const edge of edges.filter((e) => highlight.edges.includes(e.id))) {
      ids.add(edge.source);
      ids.add(edge.target);
    }
    if (ids.size > 0) {
      void flow.fitView({
        nodes: [...ids].map((id) => ({ id })),
        duration: 400,
        padding: 0.4,
        maxZoom: INITIAL_ZOOM,
      });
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
        defaultViewport={{ x: 0, y: 0, zoom: INITIAL_ZOOM }}
        minZoom={0.15}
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
        <MiniMap
          nodeStrokeWidth={3}
          pannable
          zoomable
          className={styles.minimap}
        />
        <Background gap={20} size={1} color="var(--color-gray-200)" />
      </ReactFlow>
    </div>
  );
}
