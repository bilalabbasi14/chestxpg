// The study page body: header, playback with the step panel, and the report view (design
// §3.4, §3.5).
import { useState } from "react";

import type { GraphDetail, Highlight } from "../graph/types";
import type { RunDetail } from "../run/types";
import type { AsyncState } from "../ui/useAsync";
import rv from "../ui/reviewer.module.css";
import { Playback } from "./PlaybackView";
import { conflictClasses, noStepsNotice, replayWarning } from "./playback";
import { RegionStripView } from "./RegionStripView";
import { citedEntries } from "./report";
import { ReportView } from "./ReportView";
import { StudyHeader } from "./StudyHeader";
import local from "./study.module.css";
import type { ReportSentence, StudyRecord, StudySteps } from "./types";

export interface StudyViewProps {
  detail: RunDetail;
  study: StudyRecord;
  steps: StudySteps;
  graph: AsyncState<GraphDetail>;
  /** The step shown first (a `stepKey`); default: the final attempt's first step. */
  initialStep?: string;
}

/** Without step records (log schema 1): the path and the final state only. */
function PathOnly({ study, coverage }: { study: StudyRecord; coverage: string[] }) {
  return (
    <section className={rv.card} aria-label="Path">
      <div className={rv.cardHeader}>
        <h3 className={rv.cardTitle}>Path</h3>
      </div>
      <div className={rv.cardBody}>
        <ol className={local.steps}>
          {study.path.map((p) => (
            <li key={p.step}>
              step {p.step} · {p.node_id} ({p.outcome})
            </li>
          ))}
        </ol>
        <h4 className={rv.sectionSub}>Regions in the final state</h4>
        <RegionStripView state={study.final_state} coverage={coverage} />
      </div>
    </section>
  );
}

export function StudyView({ detail, study, steps, graph, initialStep }: StudyViewProps) {
  const warning = replayWarning(steps);
  const notice = noStepsNotice(steps);
  const coverage = Object.keys(study.final_state.regions ?? {});
  const [sentence, setSentence] = useState<ReportSentence | null>(null);
  const highlight: Highlight | null =
    sentence === null
      ? null
      : {
          nodes: citedEntries(sentence, study.final_state.evidence ?? []).sourceNodes,
          edges: [],
        };
  return (
    <div className={rv.page}>
      <StudyHeader detail={detail} study={study} steps={steps} />
      {warning !== null && (
        <div role="alert" className={local.warning}>
          {warning}
        </div>
      )}
      {notice !== null ? (
        <>
          <p className={local.notice}>{notice}</p>
          <PathOnly study={study} coverage={coverage} />
        </>
      ) : (
        <Playback
          steps={steps}
          graph={graph}
          coverage={coverage}
          conflicts={conflictClasses(detail.summary)}
          highlight={highlight}
          {...(initialStep === undefined ? {} : { initialStep })}
        />
      )}
      <ReportView study={study} selected={sentence} onSelect={setSentence} />
    </div>
  );
}
