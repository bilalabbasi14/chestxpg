// The live run's report (decision 0013 amendment 2026-12-08). The executor writes it at the
// generate_report step and the server sends the finished study record at the end of the run;
// until then the panel says where the report comes from.
import type { StudyRecord } from "../study/types";
import styles from "./live.module.css";
import { ReportBuilder } from "./ReportBuilder";
import type { LiveStatus } from "./useLiveStream";

export interface LiveReportProps {
  study: StudyRecord | null;
  status: LiveStatus;
}

export function LiveReport({ study, status }: LiveReportProps) {
  if (study !== null) {
    // The run has finished: show the whole report and its final check.
    return <ReportBuilder study={study} visibleStepIndex={1} totalSteps={1} />;
  }
  const stopped = status === "error" || status === "cancelled";
  return (
    <div className={styles.card}>
      <div className={styles.cardHeader}>Generated Report</div>
      <p className={styles.reportPending}>
        {stopped
          ? "No report: the run stopped before it finished."
          : "The report is written in code from the evidence at the generate_report step, and appears when the run finishes."}
      </p>
    </div>
  );
}
