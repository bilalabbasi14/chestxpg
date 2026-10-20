import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { BackendBadge, StatusBadge } from "./Badge";

describe("Badge components", () => {
  it("render the badge label with no way to dismiss it", () => {
    const html = renderToStaticMarkup(<BackendBadge kind="scripted" />);

    expect(html).toContain("SIMULATED");
    expect(html).not.toContain("<button");
  });

  it("render DRAFT for a draft graph", () => {
    expect(renderToStaticMarkup(<StatusBadge status="draft" />)).toContain("DRAFT");
  });

  it("render an unknown backend kind as unknown", () => {
    expect(renderToStaticMarkup(<BackendBadge kind="other" />)).toContain(
      "backend: unknown (other)",
    );
  });

  it("render nothing only for model backends and frozen graphs", () => {
    expect(renderToStaticMarkup(<BackendBadge kind="model" />)).toBe("");
    expect(renderToStaticMarkup(<StatusBadge status="frozen" />)).toBe("");
  });
});
