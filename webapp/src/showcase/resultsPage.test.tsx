import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ResultsPage } from "./ResultsPage";

const html = renderToStaticMarkup(<ResultsPage />);

describe("results page", () => {
  it("shows no scores and ranks no arm", () => {
    expect(html).not.toMatch(/\d\.\d/);
    expect(html).not.toMatch(/highest|best|placeholder|illustrative/i);
  });

  it("names the pre-registered primary comparison", () => {
    expect(html).toContain("GREEN clinically significant errors per study");
    expect(html).toContain("D − B");
  });

  it("gives the direction of every evaluator", () => {
    const rows = [...html.matchAll(/<tr><td>(.*?)<\/td>.*?<td>(Lower|Higher)<\/td>/g)].map(
      (m) => [m[1], m[2]],
    );
    expect(rows).toEqual([
      ["GREEN clinically significant errors per study", "Lower"],
      ["CheXbert asserted disagreements per study", "Lower"],
      ["RadGraph F1", "Higher"],
    ]);
  });

  it("says where the results are reported", () => {
    expect(html).toContain("reported in the research paper");
  });
});
