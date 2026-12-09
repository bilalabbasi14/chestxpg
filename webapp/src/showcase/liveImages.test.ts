import { describe, expect, it } from "vitest";

import { runRequestBody } from "./liveImages";

describe("live run request", () => {
  it("names only the scenario for a scripted run", () => {
    expect(JSON.parse(runRequestBody("effusion", null))).toEqual({ scenario: "effusion" });
  });

  it("names the image a real model reads", () => {
    expect(JSON.parse(runRequestBody("normal", "ab12"))).toEqual({
      scenario: "normal",
      image_ref: "ab12",
    });
  });
});
