import { createContext, useContext } from "react";

import type { DemoCase, DemoManifest, VocabSummary } from "./types";

const DEMO_BASE = "/demo";

async function fetchJson<T>(path: string): Promise<T> {
  const response = await fetch(`${DEMO_BASE}${path}`);
  if (!response.ok) {
    throw new Error(`Failed to load ${path}: ${String(response.status)}`);
  }
  return (await response.json()) as T;
}

export function loadManifest(): Promise<DemoManifest> {
  return fetchJson<DemoManifest>("/manifest.json");
}

export function loadVocabSummary(): Promise<VocabSummary> {
  return fetchJson<VocabSummary>("/vocabulary-summary.json");
}

const caseCache = new Map<string, Promise<DemoCase>>();

export function loadDemoCase(caseId: string): Promise<DemoCase> {
  let pending = caseCache.get(caseId);
  if (!pending) {
    pending = fetchJson<DemoCase>(`/cases/${encodeURIComponent(caseId)}/case.json`);
    caseCache.set(caseId, pending);
  }
  return pending;
}

export interface DemoDataApi {
  manifest: () => Promise<DemoManifest>;
  vocabSummary: () => Promise<VocabSummary>;
  loadCase: (caseId: string) => Promise<DemoCase>;
}

const defaultApi: DemoDataApi = {
  manifest: loadManifest,
  vocabSummary: loadVocabSummary,
  loadCase: loadDemoCase,
};

export const DemoDataContext = createContext<DemoDataApi>(defaultApi);

export function useDemoData(): DemoDataApi {
  return useContext(DemoDataContext);
}
