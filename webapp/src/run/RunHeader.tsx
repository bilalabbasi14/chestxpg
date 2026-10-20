import { Link } from "react-router";

import { BackendBadge } from "../badges/Badge";
import styles from "../ui/ui.module.css";
import { vocabularyVersion } from "./header";
import local from "./run.module.css";
import type { Meta, RunDetail } from "./types";

/** Run identity, backends badge (never hidden, W3) and log problems (design §3.3). */
export function RunHeader({ detail, meta }: { detail: RunDetail; meta: Meta | null }) {
  const m = detail.manifest;
  return (
    <header>
      <h2>
        {m.run_id} <BackendBadge kind={detail.backend_kind} simulated={detail.simulated} />
      </h2>
      <dl className={local.facts}>
        {detail.run !== m.run_id && (
          <>
            <dt>Run folder</dt>
            <dd className={styles.mono}>{detail.run}</dd>
          </>
        )}
        <dt>Graph</dt>
        <dd>
          <Link to={`/graphs/${encodeURIComponent(m.graph_id)}`}>{m.graph_id}</Link>{" "}
          <span className={styles.mono} title="graph sha256">
            {m.graph_sha256}
          </span>
        </dd>
        <dt>Arm / split</dt>
        <dd>
          {m.arm} / {m.split}
        </dd>
        <dt>Started / ended</dt>
        <dd>
          {m.started_at ?? "—"} / {m.ended_at ?? "—"}
        </dd>
        <dt>Code version</dt>
        <dd className={styles.mono}>{m.code_version ?? "—"}</dd>
        <dt>Vocabulary</dt>
        <dd>
          {vocabularyVersion(m.vocabulary_sha256, meta)}{" "}
          <span className={styles.mono} title="vocabulary sha256">
            {m.vocabulary_sha256}
          </span>
        </dd>
        <dt>Logs</dt>
        <dd>
          log schema {m.log_schema}; step records{" "}
          {detail.steps_available ? "present" : "absent (playback shows the path only)"}
        </dd>
      </dl>
      <h3>Log problems</h3>
      {detail.problems.length === 0 ? (
        <p className={local.note}>None.</p>
      ) : (
        <ul className={styles.problems}>
          {detail.problems.map((p) => (
            <li key={`${p.file}:${String(p.line)}:${p.message}`}>
              <span className={styles.mono}>
                {p.file}:{p.line}
              </span>{" "}
              {p.message}
            </li>
          ))}
        </ul>
      )}
    </header>
  );
}
