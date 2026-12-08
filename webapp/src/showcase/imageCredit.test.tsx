import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ImageCredit } from "./ImageCredit";

const html = renderToStaticMarkup(<ImageCredit />);

describe("image credit", () => {
  it("says the findings are scripted, not read from the image", () => {
    expect(html).toMatch(/findings are scripted/i);
  });

  it("gives the credit the NIH dataset asks for", () => {
    expect(html).toContain("NIH ChestX-ray14");
    expect(html).toContain("NIH Clinical Center");
    expect(html).toContain('href="https://nihcc.app.box.com/v/ChestXray-NIHCC"');
    expect(html).toContain("CVPR 2017");
  });
});
