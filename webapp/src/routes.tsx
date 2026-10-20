import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router";

import { GraphsPage } from "./pages/GraphsPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { RunPage } from "./pages/RunPage";
import { RunsPage } from "./pages/RunsPage";
import { StudyPage } from "./pages/StudyPage";
import { Layout } from "./shell/Layout";

// The graph explorer and diff pages load React Flow; they are split into their own chunks,
// so the list and run pages do not download it.
const GraphPage = lazy(async () => ({ default: (await import("./pages/GraphPage")).GraphPage }));
const GraphDiffPage = lazy(async () => ({
  default: (await import("./pages/GraphDiffPage")).GraphDiffPage,
}));

/** A lazily loaded page; until its chunk arrives, its title and a loading line. */
function Lazy({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Suspense
      fallback={
        <section>
          <h2>{title}</h2>
          <p>Loading…</p>
        </section>
      }
    >
      {children}
    </Suspense>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to="/graphs" replace />} />
        <Route path="graphs" element={<GraphsPage />} />
        <Route
          path="graphs/diff"
          element={
            <Lazy title="Graph diff">
              <GraphDiffPage />
            </Lazy>
          }
        />
        <Route
          path="graphs/:graphId"
          element={
            <Lazy title="Graph">
              <GraphPage />
            </Lazy>
          }
        />
        <Route path="runs" element={<RunsPage />} />
        <Route path="runs/:run" element={<RunPage />} />
        <Route path="runs/:run/studies/:studyHash" element={<StudyPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
