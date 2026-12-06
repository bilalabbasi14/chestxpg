import { Link } from "react-router";

import rv from "../ui/reviewer.module.css";
import local from "./run.module.css";
import { shortHash, stepRecordsText, studyPath } from "./studies";
import type { StudyOverview } from "./types";

function OutcomeCell({ study }: { study: StudyOverview }) {
  const outcome = study.final_outcome ?? "no path";
  const isOk = outcome === "ok";
  return (
    <span className={isOk ? local.outcomeOk : local.outcomeFail}>
      {outcome}
    </span>
  );
}

/** The run's studies (design §3.3); each row opens the study page. */
export function StudyListView({ run, studies }: { run: string; studies: StudyOverview[] }) {
  if (studies.length === 0) {
    return <p className={rv.empty}>No studies in this run.</p>;
  }
  return (
    <div className={rv.card}>
      <div className={rv.cardHeader}>
        <h3 className={rv.cardTitle}>
          {studies.length} {studies.length === 1 ? "study" : "studies"}
        </h3>
      </div>
      <table className={rv.table}>
        <thead>
          <tr>
            <th>Study</th>
            <th>Outcome</th>
            <th>Regions</th>
            <th>Normal</th>
            <th>Steps</th>
            <th>Calls</th>
            <th>Sentences</th>
            <th>Records</th>
          </tr>
        </thead>
        <tbody>
          {studies.map((s) => (
            <tr key={s.study_hash} className={local.studyRow}>
              <td>
                <Link
                  to={studyPath(run, s.study_hash)}
                  title={s.study_hash}
                  className={`${rv.link ?? ""} ${rv.mono ?? ""}`}
                >
                  {shortHash(s.study_hash)}
                </Link>
              </td>
              <td><OutcomeCell study={s} /></td>
              <td>
                <span className={`${rv.pill ?? ""} ${rv.pillSuccess ?? ""}`}>{s.regions_assessed}</span>
                {" / "}
                <span className={`${rv.pill ?? ""} ${s.regions_not_assessed > 0 ? (rv.pillWarning ?? "") : (rv.pillNeutral ?? "")}`}>
                  {s.regions_not_assessed}
                </span>
              </td>
              <td>{s.study_normal ?? "—"}</td>
              <td>{s.path_steps}</td>
              <td>{s.calls}</td>
              <td>{s.report_sentences}</td>
              <td>{stepRecordsText(s)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
