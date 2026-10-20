import { keyedEdges, nodeFields } from "./elements";
import styles from "./graph.module.css";
import type { Graph, Selection } from "./types";

function shown(value: unknown): string {
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** The selected node (every field) or edge (relation, full condition, guidance and
 * pitfalls: the C8 edge-text audit, never truncated). */
export function DetailPanel({ graph, selection }: { graph: Graph; selection: Selection | null }) {
  if (selection === null) {
    return (
      <section className={styles.panel}>
        <h3>Details</h3>
        <p className={styles.muted}>Select a node or an edge.</p>
      </section>
    );
  }
  if (selection.kind === "node") {
    const node = graph.nodes.find((n) => n.id === selection.id);
    return (
      <section className={styles.panel} aria-label="node details">
        <h3 className={styles.mono}>{selection.id}</h3>
        {node === undefined ? (
          <p>Not a node of this graph: an edge refers to it.</p>
        ) : (
          <dl className={styles.fields}>
            <dt>type</dt>
            <dd>{node.type}</dd>
            {nodeFields(node).map(([name, value]) => (
              <FieldRow key={name} name={name} value={shown(value)} />
            ))}
          </dl>
        )}
      </section>
    );
  }
  const keyed = keyedEdges(graph.edges).find((k) => k.id === selection.id);
  if (keyed === undefined) {
    return (
      <section className={styles.panel}>
        <h3>Edge</h3>
        <p>Not an edge of this graph.</p>
      </section>
    );
  }
  const { edge, number } = keyed;
  return (
    <section className={styles.panel} aria-label="edge details">
      <h3>
        E{number} {edge.relation}
      </h3>
      <dl className={styles.fields}>
        <FieldRow name="source" value={edge.source} />
        <FieldRow name="target" value={edge.target} />
        <FieldRow name="relation" value={edge.relation} />
        <FieldRow name="condition" value={edge.condition ?? "none (unconditional)"} />
        <FieldRow name="guidance" value={edge.guidance ?? "—"} />
        <FieldRow name="pitfalls" value={edge.pitfalls ?? "—"} />
      </dl>
    </section>
  );
}

function FieldRow({ name, value }: { name: string; value: string }) {
  return (
    <>
      <dt>{name}</dt>
      <dd className={styles.mono}>{value}</dd>
    </>
  );
}
