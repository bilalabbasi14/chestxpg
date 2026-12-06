import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";

import { DISCLAIMER } from "../shell/DisclaimerBar";
import { Layout } from "../shell/Layout";
import { RUN } from "../test-fixtures";
import type { AsyncState } from "../ui/useAsync";
import { RunView } from "./RunView";
import type { Meta, RunDetail, StudyList } from "./types";

function inShell(page: ReactNode): string {
  return renderToStaticMarkup(
    <MemoryRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="*" element={page} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

const ok = <T,>(data: T): AsyncState<T> => ({ status: "ok", data });

function page(
  detail: RunDetail = RUN.detail,
  studies: AsyncState<StudyList> = ok(RUN.studies),
  meta: AsyncState<Meta> = ok(RUN.meta),
): string {
  return inShell(<RunView detail={detail} meta={meta} studies={studies} />);
}

describe("run page, server-rendered", () => {
  it("shows the disclaimer, the header, the dashboard and the study list", () => {
    const html = page();

    expect(html).toContain(DISCLAIMER);
    expect(html).toContain(RUN.detail.manifest.run_id);
    expect(html).toContain("Coverage and traceability");
    expect(html).toContain("Failures");
    expect(html).toContain("Conflicts");
    expect(html).toContain("Guidance");
    expect(html).toContain("Cost");
    expect(html).toContain("100.0% (35 / 35)"); // region coverage of the demo run
    for (const study of RUN.studies.studies) {
      expect(html).toContain(`title="${study.study_hash}"`);
      expect(html).toContain(`href="/runs/${RUN.run}/studies/${study.study_hash}"`);
    }
  });

  it("links the graph to its explorer and shows the run's identity fields", () => {
    const html = page();
    const m = RUN.detail.manifest;

    expect(html).toContain(`href="/graphs/${m.graph_id}"`);
    expect(html).toContain(m.arm);
    expect(html).toContain(m.split);
    expect(html).toContain(String(m.started_at));
    expect(html).toContain(String(m.ended_at));
    expect(html).toContain(String(m.code_version));
    expect(html).toContain(m.vocabulary_sha256);
    expect(html).toContain(String(RUN.meta.vocabulary_version)); // same hash as the app's
    expect(html).toContain(String(m.log_schema)); // log schema shown in stat card
    expect(html).toContain("Log schema");
  });

  it("shows SIMULATED for a scripted run, which no prop can hide", () => {
    expect(RUN.detail.backend_kind).toBe("scripted");
    expect(page()).toContain("SIMULATED");
  });

  it("shows an unknown or unrecorded backend as such", () => {
    const unknown = { ...RUN.detail, backend_kind: null, simulated: false };

    expect(page(unknown)).toContain("backend: not recorded");
    expect(page(unknown)).not.toContain("SIMULATED");
  });

  it("does not claim the vocabulary version when the run's hash differs", () => {
    const other = {
      ...RUN.detail,
      manifest: { ...RUN.detail.manifest, vocabulary_sha256: "f".repeat(64) },
    };
    const html = page(other);

    expect(html).toContain("f".repeat(64));
    expect(html).not.toContain(String(RUN.meta.vocabulary_version));
  });

  it("lists log problems with file:line and message", () => {
    const problem = { file: "steps.jsonl", line: 12, message: "truncated last line" };
    const html = page({ ...RUN.detail, problems: [problem] });

    expect(html).toContain("steps.jsonl:12");
    expect(html).toContain("truncated last line");
  });

  it("renders the header and dashboard while the study list is loading", () => {
    const html = page(RUN.detail, { status: "loading" });

    expect(html).toContain(DISCLAIMER);
    expect(html).toContain("Coverage and traceability");
    expect(html).toContain("Loading");
  });
});
