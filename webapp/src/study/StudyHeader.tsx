import { Link } from "react-router";

import { BackendBadge } from "../badges/Badge";
import { shortHash } from "../run/studies";
import type { RunDetail } from "../run/types";
import styles from "../ui/ui.module.css";
import local from "./study.module.css";
import type { StudyRecord, StudySteps } from "./types";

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
  return (
    <header>
      <h2>
        Study{" "}
        <span className={styles.mono} title={study.study_hash}>
          {shortHash(study.study_hash)}
        </span>{" "}
        <BackendBadge kind={detail.backend_kind} simulated={detail.simulated} />
      </h2>
      <p className={local.facts}>
        Run <Link to={`/runs/${encodeURIComponent(detail.run)}`}>{detail.run}</Link> · graph{" "}
        <Link to={`/graphs/${encodeURIComponent(study.graph_id)}`}>{study.graph_id}</Link>
      </p>
      <p className={local.facts}>
        outcome: {outcome} · attempts: {attempts} · calls used: {study.totals.calls} ·
        study_normal: {study.final_state.derived?.study_normal ?? "not computed"}
      </p>
    </header>
  );
}
