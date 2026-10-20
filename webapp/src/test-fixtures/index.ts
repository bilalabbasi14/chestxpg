// Typed access to the fixtures exported by scripts/export_webapp_fixtures.py: exactly what
// the API serves for the registered seed, the repository's fixture graphs and a SIMULATED
// demo run. A Python integrity test keeps them equal to a fresh export.
import type { GraphDetail, GraphDiff, ValidationReport } from "../graph/types";
import type { Meta, RunDetail, StudyList } from "../run/types";
import type { StudyRecord, StudySteps } from "../study/types";
import diffsJson from "./diffs.json";
import graphsJson from "./graphs.json";
import runsJson from "./runs.json";
import studiesJson from "./studies.json";
import validationJson from "./validation.json";
import vizStylesJson from "./viz_styles.json";

interface GraphFixtures {
  seed: string;
  valid: string[];
  invalid: string[];
  graphs: Record<string, GraphDetail>;
}

export interface DiffFixture {
  old: string;
  new: string;
  diff: GraphDiff;
}

export interface VizStyles {
  node_kinds: Record<string, string>;
  diff_statuses: Record<string, string>;
  diff_links: Record<string, string>;
}

const graphs = graphsJson as unknown as GraphFixtures;

export const SEED_ID = graphs.seed;
export const VALID_IDS = graphs.valid;
export const INVALID_IDS = graphs.invalid;
export const VALIDATION = validationJson as unknown as Record<string, ValidationReport>;
export const DIFFS = diffsJson as unknown as DiffFixture[];
export const VIZ_STYLES = vizStylesJson as VizStyles;

export function detail(graphId: string): GraphDetail {
  const found = graphs.graphs[graphId];
  if (found === undefined) {
    throw new Error(`no fixture graph ${graphId}`);
  }
  return found;
}

export function report(graphId: string): ValidationReport {
  const found = VALIDATION[graphId];
  if (found === undefined) {
    throw new Error(`no fixture validation report for ${graphId}`);
  }
  return found;
}

/** The demo run: GET /meta, /runs/{run} and /runs/{run}/studies. */
export interface RunFixture {
  run: string;
  meta: Meta;
  detail: RunDetail;
  studies: StudyList;
}

export const RUN = runsJson as unknown as RunFixture;

/** The demo run's scenarios: GET /runs/{run}/studies/{hash} and .../steps for each. */
export interface StudyFixture {
  study_hash: string;
  study: StudyRecord;
  steps: StudySteps;
}

export const SCENARIOS = [
  "normal",
  "effusion-left-indeterminate",
  "pneumothorax-side-unspecified",
  "consolidation-right-indeterminate",
  "cardiomegaly-probable",
] as const;
export type ScenarioName = (typeof SCENARIOS)[number];

const studies = studiesJson as unknown as { run: string; scenarios: Record<string, StudyFixture> };

export function scenario(name: ScenarioName): StudyFixture {
  const found = studies.scenarios[name];
  if (found === undefined) {
    throw new Error(`no fixture study ${name}`);
  }
  return found;
}
