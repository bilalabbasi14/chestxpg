// The run page body: header, summary dashboard and study list (design §3.3, §3.6).
import rv from "../ui/reviewer.module.css";
import { AsyncView } from "../ui/AsyncView";
import type { AsyncState } from "../ui/useAsync";
import { RunHeader } from "./RunHeader";
import { StudyListView } from "./StudyListView";
import { SummaryDashboard } from "./SummaryDashboard";
import type { Meta, RunDetail, StudyList } from "./types";

export interface RunViewProps {
  detail: RunDetail;
  /** The app's meta, for the vocabulary version; the header works without it. */
  meta: AsyncState<Meta>;
  studies: AsyncState<StudyList>;
}

export function RunView({ detail, meta, studies }: RunViewProps) {
  return (
    <div className={rv.page}>
      <RunHeader detail={detail} meta={meta.status === "ok" ? meta.data : null} />
      <SummaryDashboard summary={detail.summary} />
      <div className={rv.section}>
        <h2 className={rv.sectionTitle}>Studies</h2>
        <AsyncView state={studies}>
          {(list) => <StudyListView run={detail.run} studies={list.studies} />}
        </AsyncView>
      </div>
    </div>
  );
}
