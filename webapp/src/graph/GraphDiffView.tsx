import { useMemo } from "react";
import { Link } from "react-router";

import { StatusBadge } from "../badges/Badge";
import { diffElements } from "./diff";
import styles from "./graph.module.css";
import { GraphCanvas } from "./GraphCanvas";
import { nodeFields } from "./elements";
import type { GraphDetail, GraphDiff, GraphNode } from "./types";

export interface GraphDiffViewProps {
  old: GraphDetail;
  new: GraphDetail;
  diff: GraphDiff;
}

type Change = GraphDiff["graph_fields"][number];

function shown(value: unknown): string {
  if (value === undefined || value === null) return "—";
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** Both graphs in one canvas, coloured added / removed / changed as in the viz diff, and
 * the field-by-field change list (design §3.2). */
export function GraphDiffView({ old, new: next, diff }: GraphDiffViewProps) {
  const elements = useMemo(
    () => diffElements(old.graph, next.graph, diff),
    [old.graph, next.graph, diff],
  );
  const counts = [
    ["nodes added", diff.nodes_added.length],
    ["nodes removed", diff.nodes_removed.length],
    ["nodes changed", diff.nodes_changed.length],
    ["edges added", diff.edges_added.length],
    ["edges removed", diff.edges_removed.length],
    ["edges changed", diff.edges_changed.length],
    ["graph fields changed", diff.graph_fields.length],
  ] as const;
  return (
    <section>
      <h2>
        <Link className={styles.mono} to={`/graphs/${encodeURIComponent(diff.old_id)}`}>
          {diff.old_id}
        </Link>{" "}
        <StatusBadge status={old.header.status} /> →{" "}
        <Link className={styles.mono} to={`/graphs/${encodeURIComponent(diff.new_id)}`}>
          {diff.new_id}
        </Link>{" "}
        <StatusBadge status={next.header.status} />
      </h2>
      <p>
        {counts.map(([name, n]) => `${name}: ${String(n)}`).join(" · ")} · node order changed:{" "}
        {diff.node_order_changed ? "yes" : "no"}
      </p>
      <p className={styles.muted}>
        Green: added · red, dashed: removed · amber: changed; unchanged elements keep their
        role colours.
      </p>
      <GraphCanvas nodes={elements.nodes} edges={elements.edges} />
      <ChangeTable title="Graph fields changed" rows={diff.graph_fields.map((c) => ["", c])} />
      <NodeTable title="Nodes added" nodes={diff.nodes_added} />
      <NodeTable title="Nodes removed" nodes={diff.nodes_removed} />
      <ChangeTable
        title="Nodes changed"
        rows={diff.nodes_changed.flatMap((n) => n.changes.map((c) => [n.node_id, c] as const))}
      />
      <EdgeTable title="Edges added" edges={diff.edges_added} />
      <EdgeTable title="Edges removed" edges={diff.edges_removed} />
      <ChangeTable
        title="Edges changed"
        rows={diff.edges_changed.flatMap((e) =>
          e.changes.map((c) => [`${e.source} → ${e.target}`, c] as const),
        )}
      />
    </section>
  );
}

function ChangeTable({ title, rows }: { title: string; rows: (readonly [string, Change])[] }) {
  return (
    <>
      <h3>{title}</h3>
      {rows.length === 0 ? (
        <p className={styles.muted}>None.</p>
      ) : (
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Element</th>
              <th>Field</th>
              <th>Old</th>
              <th>New</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([element, change], i) => (
              <tr key={i}>
                <td className={styles.mono}>{element || "graph"}</td>
                <td className={styles.mono}>{change.field}</td>
                <td className={styles.cell}>{shown(change.old)}</td>
                <td className={styles.cell}>{shown(change.new)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

function NodeTable({ title, nodes }: { title: string; nodes: GraphNode[] }) {
  return (
    <>
      <h3>{title}</h3>
      {nodes.length === 0 ? (
        <p className={styles.muted}>None.</p>
      ) : (
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Node</th>
              <th>Type</th>
              <th>Fields</th>
            </tr>
          </thead>
          <tbody>
            {nodes.map((node) => (
              <tr key={node.id}>
                <td className={styles.mono}>{node.id}</td>
                <td>{node.type}</td>
                <td className={styles.cell}>
                  {nodeFields(node)
                    .map(([name, value]) => `${name}: ${shown(value)}`)
                    .join("\n")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

function EdgeTable({ title, edges }: { title: string; edges: GraphDiff["edges_added"] }) {
  return (
    <>
      <h3>{title}</h3>
      {edges.length === 0 ? (
        <p className={styles.muted}>None.</p>
      ) : (
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Source</th>
              <th>Target</th>
              <th>Relation</th>
              <th>Condition</th>
              <th>Guidance</th>
              <th>Pitfalls</th>
            </tr>
          </thead>
          <tbody>
            {edges.map(({ edge, index }) => (
              <tr key={`${edge.source}->${edge.target}#${String(index)}`}>
                <td className={styles.mono}>{edge.source}</td>
                <td className={styles.mono}>{edge.target}</td>
                <td>{edge.relation}</td>
                <td className={styles.cell}>{shown(edge.condition)}</td>
                <td className={styles.cell}>{shown(edge.guidance)}</td>
                <td className={styles.cell}>{shown(edge.pitfalls)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
