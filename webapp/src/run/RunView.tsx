// The run page body: header, summary dashboard and study list (design §3.3, §3.6).
// Stub: implemented with the run page.
import type { ReactNode } from "react";

import type { AsyncState } from "../ui/useAsync";
import type { Meta, RunDetail, StudyList } from "./types";

export interface RunViewProps {
  detail: RunDetail;
  meta: AsyncState<Meta>;
  studies: AsyncState<StudyList>;
}

export function RunView(_props: RunViewProps): ReactNode {
  throw new Error("not implemented");
}
