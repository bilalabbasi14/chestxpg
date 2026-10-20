import { Link } from "react-router";

import { StatusBadge } from "../badges/Badge";
import styles from "./graph.module.css";
import type { GraphHeader } from "./types";

/** Identity, hashes, status, vocabulary, budget (placeholders exactly as written) and the
 * coverage list, as in the Markdown render's header. */
export function GraphHeaderView({ header }: { header: GraphHeader }) {
  const { budget, cycle_policy: cycles } = header;
  return (
    <>
      <h2>
        <span className={styles.mono}>{header.graph_id}</span> <StatusBadge status={header.status} />
      </h2>
      <dl className={styles.header}>
        <dt>Parent</dt>
        <dd className={styles.mono}>{header.parent_id ?? "—"}</dd>
        <dt>Status</dt>
        <dd>{header.status}</dd>
        <dt>Canonical hash</dt>
        <dd className={styles.mono}>{header.sha256}</dd>
        <dt>Schema</dt>
        <dd>{header.schema_version}</dd>
        <dt>Vocabulary</dt>
        <dd>{header.vocabulary_version}</dd>
        <dt>Vocabulary hash</dt>
        <dd className={styles.mono}>{header.vocabulary_sha256 ?? "not recorded"}</dd>
        <dt>Call cap</dt>
        <dd className={styles.mono}>{String(budget.max_calls)}</dd>
        <dt>Reserved for guaranteed</dt>
        <dd className={styles.mono}>{String(budget.reserved_for_guaranteed)}</dd>
        <dt>Cycles</dt>
        <dd>
          {cycles.allow_cycles ? "allowed" : "not allowed"}, at most{" "}
          {cycles.max_revisits_per_node} visit(s) per node
        </dd>
        <dt>Coverage list</dt>
        <dd>{header.coverage_list.join(", ")}</dd>
      </dl>
      <p>
        <Link to={diffLink(header)}>
          {header.parent_id === null ? "Compare with another graph" : "Compare with parent"}
        </Link>
      </p>
    </>
  );
}

/** The diff page for this graph: against its parent, or against itself to pick another. */
export function diffLink(header: GraphHeader): string {
  const params = new URLSearchParams({ old: header.parent_id ?? header.graph_id, new: header.graph_id });
  return `/graphs/diff?${params.toString()}`;
}
