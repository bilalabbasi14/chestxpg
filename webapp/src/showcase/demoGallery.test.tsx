import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import manifest from "../../public/demo/manifest.json";
import { CaseCard } from "./DemoGalleryPage";
import { ImageCredit } from "./ImageCredit";
import type { DemoManifest } from "./types";

const cases: DemoManifest["cases"] = manifest.cases;

function card(index: number): string {
  const c = cases[index];
  if (c === undefined) throw new Error("no such case");
  return renderToStaticMarkup(
    <MemoryRouter>
      <CaseCard c={c} />
    </MemoryRouter>,
  );
}

describe("demo case cards", () => {
  it("show each case's own X-ray, not a placeholder", () => {
    cases.forEach((c, i) => {
      const html = card(i);
      expect(html).toContain(`src="${c.imageUrl}"`);
      expect(html).toContain(`alt="Chest X-ray: ${c.name}"`);
      expect(html).not.toContain("Chest X-ray preview");
    });
  });

  it("link to the case's playback", () => {
    expect(card(0)).toContain(`href="/demo/${cases[0]?.id ?? ""}"`);
  });
});

describe("image credit for several images", () => {
  it("speaks of the cases and images in the plural", () => {
    const html = renderToStaticMarkup(<ImageCredit plural />);
    expect(html).toMatch(/Simulated cases: the findings are scripted, not read from these images/);
    expect(html).toContain("NIH Clinical Center");
  });
});
