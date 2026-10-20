// The study page body: header, playback with the step panel, and the report view (design
// §3.4, §3.5). Stub: implemented with the playback, step panel and report view.
import type { ReactNode } from "react";

import type { GraphDetail } from "../graph/types";
import type { RunDetail } from "../run/types";
import type { AsyncState } from "../ui/useAsync";
import type { StudyRecord, StudySteps } from "./types";

export interface StudyViewProps {
  detail: RunDetail;
  study: StudyRecord;
  steps: StudySteps;
  graph: AsyncState<GraphDetail>;
  /** The step shown first (a `stepKey`); default: the final attempt's first step. */
  initialStep?: string;
}

export function StudyView(_props: StudyViewProps): ReactNode {
  throw new Error("not implemented");
}
