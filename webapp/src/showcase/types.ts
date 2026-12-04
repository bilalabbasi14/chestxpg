import type { GraphDetail } from "../graph/types";
import type { StudyRecord, StudySteps } from "../study/types";

export interface DemoManifest {
  cases: DemoCaseSummary[];
}

export interface DemoCaseSummary {
  id: string;
  name: string;
  description: string;
  findings: string[];
  stepCount: number;
  imageUrl: string;
}

export interface DemoCase {
  meta: DemoCaseMeta;
  graph: GraphDetail;
  study: StudyRecord;
  steps: StudySteps;
  images: DemoCaseImages;
}

export interface DemoCaseMeta {
  id: string;
  name: string;
  description: string;
  findings: string[];
}

export interface DemoCaseImages {
  full: string;
  crop_left: string;
  crop_right: string;
}

export interface VocabSummary {
  regions: VocabRegion[];
  concepts: VocabConcept[];
}

export interface VocabRegion {
  id: string;
  display: string;
  scope: string[];
  concepts: string[];
}

export interface VocabConcept {
  id: string;
  display: string | null;
  pertinent_negative: boolean;
  owner_region: string | null;
}
