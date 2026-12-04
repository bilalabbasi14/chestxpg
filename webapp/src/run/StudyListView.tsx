import { Link } from "react-router";

import rv from "../ui/reviewer.module.css";
import { outcomeOverview, shortHash, stepRecordsText, studyPath } from "./studies";
import type { StudyOverview } from "./types";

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
            <th>Path steps</th>
            <th>Calls</th>
            <th>Report sentences</th>
            <th>Step records</th>
          </tr>
        </thead>
        <tbody>
          {studies.map((s) => (
            <tr key={s.study_hash}>
              <td>
                <Link
                  to={studyPath(run, s.study_hash)}
                  title={s.study_hash}
                  className={`${rv.link ?? ""} ${rv.mono ?? ""}`}
                >
                  {shortHash(s.study_hash)}
                </Link>
              </td>
              <td>{outcomeOverview(s)}</td>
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
