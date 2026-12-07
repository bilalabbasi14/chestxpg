import { Link } from "react-router";

import { BackendBadge } from "../badges/Badge";
import { shortHash } from "../run/studies";
import type { RunDetail } from "../run/types";
import rv from "../ui/reviewer.module.css";
import type { StudyRecord, StudySteps } from "./types";

function outcomePill(outcome: string): string {
  if (outcome === "ok" || outcome === "complete") return rv.pillSuccess ?? "";
  if (outcome === "no path") return rv.pillNeutral ?? "";
  return rv.pillWarning ?? "";
}

/** Study identity and outcome (design §3.4); the backends badge is never hidden (W3). */
export function StudyHeader({
  detail,
  study,
  steps,
}: {
  detail: RunDetail;
  study: StudyRecord;
  steps: StudySteps;
}) {
  const outcome = study.path.at(-1)?.outcome ?? "no path";
  const attempts = steps.available ? String(steps.final_attempt ?? "—") : "not recorded";
  const regions = Object.keys(study.final_state.regions ?? {});
  const assessed = regions.length;
  return (
    <header>
      <h1 className={rv.pageTitle}>
        Study{" "}
        <span className={rv.mono} title={study.study_hash}>
          {shortHash(study.study_hash)}
        </span>{" "}
        <BackendBadge kind={detail.backend_kind} simulated={detail.simulated} />
      </h1>
      <p className={rv.note}>
        Run <Link to={`/runs/${encodeURIComponent(detail.run)}`} className={rv.link}>{detail.run}</Link> · graph{" "}
        <Link to={`/graphs/${encodeURIComponent(study.graph_id)}`} className={rv.link}>{study.graph_id}</Link>
      </p>
      <div className={rv.statsGrid}>
        <div className={rv.stat}>
          <p className={rv.statValue}>
            <span className={`${rv.pill ?? ""} ${outcomePill(outcome)}`}>{outcome}</span>
          </p>
          <p className={rv.statLabel}>Outcome</p>
        </div>
        <div className={rv.stat}>
          <p className={rv.statValue}>{attempts}</p>
          <p className={rv.statLabel}>Attempts</p>
        </div>
        <div className={rv.stat}>
          <p className={rv.statValue}>{study.totals.calls}</p>
          <p className={rv.statLabel}>Calls used</p>
        </div>
        <div className={rv.stat}>
          <p className={rv.statValue}>{assessed}</p>
          <p className={rv.statLabel}>Regions</p>
        </div>
        <div className={rv.stat}>
          <p className={rv.statValue}>{study.final_state.derived?.study_normal ?? "n/a"}</p>
          <p className={rv.statLabel}>Study normal</p>
        </div>
      </div>
    </header>
  );
}
