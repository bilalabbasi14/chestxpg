import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";

import { Layout } from "../shell/Layout";
import { DISCLAIMER } from "../shell/DisclaimerBar";
import { DIFFS, SEED_ID, detail, report } from "../test-fixtures";
import { GraphDiffView } from "./GraphDiffView";
import { GraphExplorer } from "./GraphExplorer";
import { EXPECTED_UNTIL_P0 } from "./validation";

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

describe("graph explorer, server-rendered", () => {
  it.fails("shows the header, the canvas, the validation panel and the disclaimer", () => {
    const html = inShell(
      <GraphExplorer
        detail={detail(SEED_ID)}
        validation={{ status: "ok", data: report(SEED_ID) }}
      />,
    );

    expect(html).toContain(DISCLAIMER);
    expect(html).toContain(SEED_ID);
    expect(html).toContain("DRAFT");
    expect(html).toContain("&lt;set from P0&gt;"); // the budget placeholder as written
    expect(html).toContain(EXPECTED_UNTIL_P0);
    expect(html).toContain("not realised calls");
    expect(html).toContain("assess_pleura");
  });

  it.fails("renders while the validation report is loading", () => {
    const html = inShell(
      <GraphExplorer detail={detail("backbone")} validation={{ status: "loading" }} />,
    );

    expect(html).toContain(DISCLAIMER);
    expect(html).toContain("Loading");
  });
});

describe("graph diff, server-rendered", () => {
  it.fails("shows both graphs, the change list and the disclaimer", () => {
    const fixture = DIFFS.find((d) => d.new === "merged-lungs");
    if (fixture === undefined) throw new Error("no merged-lungs diff fixture");
    const html = inShell(
      <GraphDiffView old={detail(fixture.old)} new={detail(fixture.new)} diff={fixture.diff} />,
    );

    expect(html).toContain(DISCLAIMER);
    expect(html).toContain("Nodes removed");
    expect(html).toContain("assess_lung_left");
    expect(html).toContain("covers");
  });
});
