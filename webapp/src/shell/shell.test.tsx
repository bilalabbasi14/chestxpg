import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import openapi from "../api/openapi.json";
import { AppRoutes } from "../routes";
import { DISCLAIMER } from "./DisclaimerBar";

function render(path: string): string {
  return renderToStaticMarkup(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

const HASH = "a".repeat(64);
const PATHS = [
  "/",
  "/demo",
  "/methodology",
  "/results",
  "/live",
  "/graphs",
  "/graphs/seed-v0-draft",
  "/runs",
  "/runs/demo-1",
  `/runs/demo-1/studies/${HASH}`,
  "/no/such/page",
];

describe("disclaimer (W3, spec §13 item 1)", () => {
  it("is the API's disclaimer text", () => {
    expect(DISCLAIMER).toBe("Research use only — not a diagnostic device");
    expect(openapi.info.description).toContain(DISCLAIMER);
  });

  it.each(PATHS)("is rendered first on %s, with no way to dismiss it", (path) => {
    const html = render(path);
    const bar = html.indexOf(DISCLAIMER);

    expect(bar).toBeGreaterThanOrEqual(0);
    expect(bar).toBeLessThan(html.indexOf("ChestXPG"));
    expect(html).not.toContain("<button");
  });
});

const LOADING_PATHS = PATHS.slice(1, -1).filter((p) => p !== "/live" && p !== "/results");

describe("routes", () => {
  it("shows the not-found page for unknown paths", () => {
    expect(render("/no/such/page")).toContain("Not found");
  });

  it.each(LOADING_PATHS)("shows a loading state on %s before data arrives", (path) => {
    expect(render(path)).toContain("Loading");
  });

  it("shows a checking state on /live before the backend responds", () => {
    expect(render("/live")).toContain("Checking");
  });
});
