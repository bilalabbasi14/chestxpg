import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import { ApiError } from "../api/client";
import { AsyncView } from "./AsyncView";
import type { AsyncState } from "./useAsync";

function render(state: AsyncState<string>): string {
  return renderToStaticMarkup(
    <MemoryRouter>
      <AsyncView state={state}>{(data) => <p>data: {data}</p>}</AsyncView>
    </MemoryRouter>,
  );
}

describe("AsyncView", () => {
  it("shows loading", () => {
    expect(render({ status: "loading" })).toContain("Loading");
  });

  it("shows the data", () => {
    expect(render({ status: "ok", data: "x" })).toContain("data: x");
  });

  it("shows not found for a 404", () => {
    const error = new ApiError("not_found", 404, "/api/v1/runs/x", "HTTP 404");

    expect(render({ status: "error", error })).toContain("Not found");
  });

  it("shows other errors with their request", () => {
    const error = new ApiError("network", null, "/api/v1/runs", "request failed");
    const html = render({ status: "error", error });

    expect(html).toContain("Could not load");
    expect(html).toContain("/api/v1/runs");
    expect(html).toContain("request failed");
  });
});
