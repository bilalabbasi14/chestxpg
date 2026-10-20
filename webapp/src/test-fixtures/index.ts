// Typed access to the fixtures exported by scripts/export_webapp_fixtures.py: exactly what
// the API serves for the registered seed and the repository's fixture graphs. A Python
// integrity test keeps them equal to a fresh export.
import type { GraphDetail, GraphDiff, ValidationReport } from "../graph/types";
import diffsJson from "./diffs.json";
import graphsJson from "./graphs.json";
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
