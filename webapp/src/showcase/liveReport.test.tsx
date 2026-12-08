import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { scenario } from "../test-fixtures";
import { LiveReport } from "./LiveReport";

describe("live report panel", () => {
  it("shows every sentence of the finished run's report, with the final check", () => {
    const { study } = scenario("consolidation-right-indeterminate");
    const html = renderToStaticMarkup(<LiveReport study={study} status="completed" />);

    expect(html).toContain("Generated Report");
    expect(html).toContain("Possible right consolidation.");
    expect(html).toContain("No fracture.");
    expect(html).toContain("6 / 6 sentences");
    expect(html).toContain("coverage: pass");
  });

  it("colours each sentence by its kind", () => {
    const { study } = scenario("consolidation-right-indeterminate");
    const html = renderToStaticMarkup(<LiveReport study={study} status="completed" />);

    expect(html).toMatch(/class="[^"]*kindTag[^"]*kindFinding[^"]*">finding</);
    expect(html).toMatch(/class="[^"]*kindTag[^"]*kindNegative[^"]*">negative</);
  });

  it("says where the report comes from while the run is going", () => {
    const html = renderToStaticMarkup(<LiveReport study={null} status="running" />);

    expect(html).toContain("generate_report");
    expect(html).toMatch(/appears when the run finishes/);
  });

  it("says there is no report when the run stopped early", () => {
    for (const status of ["error", "cancelled"] as const) {
      const html = renderToStaticMarkup(<LiveReport study={null} status={status} />);
      expect(html).toMatch(/No report/);
    }
  });
});
