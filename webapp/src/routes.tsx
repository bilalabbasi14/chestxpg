import { Navigate, Route, Routes } from "react-router";

import { GraphDiffPage } from "./pages/GraphDiffPage";
import { GraphPage } from "./pages/GraphPage";
import { GraphsPage } from "./pages/GraphsPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { RunPage } from "./pages/RunPage";
import { RunsPage } from "./pages/RunsPage";
import { StudyPage } from "./pages/StudyPage";
import { Layout } from "./shell/Layout";

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to="/graphs" replace />} />
        <Route path="graphs" element={<GraphsPage />} />
        <Route path="graphs/diff" element={<GraphDiffPage />} />
        <Route path="graphs/:graphId" element={<GraphPage />} />
        <Route path="runs" element={<RunsPage />} />
        <Route path="runs/:run" element={<RunPage />} />
        <Route path="runs/:run/studies/:studyHash" element={<StudyPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
