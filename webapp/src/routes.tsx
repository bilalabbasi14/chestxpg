import { lazy, Suspense, type ReactNode } from "react";
import { Route, Routes } from "react-router";

import { GraphsPage } from "./pages/GraphsPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { RunPage } from "./pages/RunPage";
import { RunsPage } from "./pages/RunsPage";
import { DemoGalleryPage } from "./showcase/DemoGalleryPage";
import { LandingPage } from "./showcase/LandingPage";
import { LivePlayback } from "./showcase/LivePlayback";
import { MethodologyPage } from "./showcase/MethodologyPage";
import { ResultsPage } from "./showcase/ResultsPage";
import { Layout } from "./shell/Layout";

// Pages that load React Flow are split into their own chunks.
const GraphPage = lazy(async () => ({ default: (await import("./pages/GraphPage")).GraphPage }));
const GraphDiffPage = lazy(async () => ({
  default: (await import("./pages/GraphDiffPage")).GraphDiffPage,
}));
const StudyPage = lazy(async () => ({ default: (await import("./pages/StudyPage")).StudyPage }));
const DemoPlaybackPage = lazy(async () => ({
  default: (await import("./showcase/DemoPlaybackPage")).DemoPlaybackPage,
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
        {/* Showcase routes */}
        <Route index element={<LandingPage />} />
        <Route path="demo" element={<DemoGalleryPage />} />
        <Route
          path="demo/:caseId"
          element={
            <Lazy title="Demo case">
              <DemoPlaybackPage />
            </Lazy>
          }
        />

        <Route path="methodology" element={<MethodologyPage />} />
        <Route path="results" element={<ResultsPage />} />
        <Route path="live" element={<LivePlayback />} />

        {/* Reviewer routes (unchanged) */}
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
        <Route
          path="runs/:run/studies/:studyHash"
          element={
            <Lazy title="Study">
              <StudyPage />
            </Lazy>
          }
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
