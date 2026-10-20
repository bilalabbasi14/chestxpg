// The run page body: header, summary dashboard and study list (design §3.3, §3.6).
import type { AsyncState } from "../ui/useAsync";
import styles from "../ui/ui.module.css";
import { RunHeader } from "./RunHeader";
import { SummaryDashboard } from "./SummaryDashboard";
import type { Meta, RunDetail, StudyList } from "./types";

export interface RunViewProps {
  detail: RunDetail;
  /** The app's meta, for the vocabulary version; the header works without it. */
  meta: AsyncState<Meta>;
  studies: AsyncState<StudyList>;
}

export function RunView({ detail, meta }: RunViewProps) {
  return (
    <section>
      <RunHeader detail={detail} meta={meta.status === "ok" ? meta.data : null} />
      <SummaryDashboard summary={detail.summary} />
      <p className={styles.placeholder}>The study list comes in a later step.</p>
    </section>
  );
}
