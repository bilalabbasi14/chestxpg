import { Link } from "react-router";

import { BackendBadge } from "../badges/Badge";
import rv from "../ui/reviewer.module.css";
import local from "./run.module.css";
import { vocabularyVersion } from "./header";
import type { Meta, RunDetail } from "./types";

/** Run identity, backends badge (never hidden, W3) and log problems (design §3.3). */
export function RunHeader({ detail, meta }: { detail: RunDetail; meta: Meta | null }) {
  const m = detail.manifest;
  return (
    <header>
      <h1 className={rv.pageTitle}>
        {m.run_id} <BackendBadge kind={detail.backend_kind} simulated={detail.simulated} />
      </h1>
      <p className={rv.note}>
        {m.arm} · {m.split} · graph{" "}
        <Link to={`/graphs/${encodeURIComponent(m.graph_id)}`} className={rv.link}>
          {m.graph_id}
        </Link>
      </p>
      <div className={rv.statsGrid}>
        <div className={rv.stat}>
          <p className={rv.statValue}>
            <span className={`${rv.pill ?? ""} ${rv.pillBlue ?? ""}`}>{m.arm}</span>
          </p>
          <p className={rv.statLabel}>Arm</p>
        </div>
        <div className={rv.stat}>
          <p className={rv.statValue}>{m.split}</p>
          <p className={rv.statLabel}>Split</p>
        </div>
        <div className={rv.stat}>
          <p className={rv.statValue}>
            {detail.steps_available ? (
              <span className={`${rv.pill ?? ""} ${rv.pillSuccess ?? ""}`}>present</span>
            ) : (
              <span className={`${rv.pill ?? ""} ${rv.pillWarning ?? ""}`}>absent</span>
            )}
          </p>
          <p className={rv.statLabel}>Step records</p>
        </div>
        <div className={rv.stat}>
          <p className={rv.statValue}>{m.log_schema}</p>
          <p className={rv.statLabel}>Log schema</p>
        </div>
      </div>
      <div className={`${rv.card ?? ""} ${local.detailCard ?? ""}`}>
        <div className={rv.cardHeader}>
          <h2 className={rv.cardTitle}>Run details</h2>
        </div>
        <div className={rv.cardBody}>
          <dl className={rv.facts}>
            {detail.run !== m.run_id && (
              <>
                <dt>Run folder</dt>
                <dd className={rv.mono}>{detail.run}</dd>
              </>
            )}
            <dt>Graph</dt>
            <dd>
              <Link to={`/graphs/${encodeURIComponent(m.graph_id)}`} className={rv.link}>
                {m.graph_id}
              </Link>{" "}
              <span className={rv.truncHash} title="graph sha256">
                {m.graph_sha256}
              </span>
            </dd>
            <dt>Started / ended</dt>
            <dd>
              {m.started_at ?? "—"} / {m.ended_at ?? "—"}
            </dd>
            <dt>Code version</dt>
            <dd className={rv.mono}>{m.code_version ?? "—"}</dd>
            <dt>Vocabulary</dt>
            <dd>
              {vocabularyVersion(m.vocabulary_sha256, meta)}{" "}
              <span className={rv.truncHash} title="vocabulary sha256">
                {m.vocabulary_sha256}
              </span>
            </dd>
          </dl>
        </div>
      </div>
      {detail.problems.length > 0 && (
        <div className={`${rv.card ?? ""} ${local.detailCard ?? ""}`}>
          <div className={rv.cardHeader}>
            <h2 className={rv.cardTitle}>Log problems</h2>
            <span className={`${rv.pill ?? ""} ${rv.pillError ?? ""}`}>{detail.problems.length}</span>
          </div>
          <div className={rv.cardBody}>
            <ul className={rv.problems}>
              {detail.problems.map((p) => (
                <li key={`${p.file}:${String(p.line)}:${p.message}`}>
                  <span className={rv.mono}>
                    {p.file}:{p.line}
                  </span>{" "}
                  {p.message}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </header>
  );
}
