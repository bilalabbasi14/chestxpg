import { describe, expect, it } from "vitest";

import { SEED_ID, detail } from "../test-fixtures";
import { cropForStep, regionForStep } from "./stepFocus";

const nodes = detail(SEED_ID).graph.nodes;

describe("cropForStep", () => {
  it("shows the crop a zoom node reads, from the graph", () => {
    expect(cropForStep("zoom_effusion_left", nodes)).toBe("left");
    expect(cropForStep("zoom_consolidation_right", nodes)).toBe("right");
  });

  it("shows the full image for every node that reads it", () => {
    expect(cropForStep("assess_pleura", nodes)).toBe("full");
    expect(cropForStep("generate_report", nodes)).toBe("full");
    expect(cropForStep(null, nodes)).toBe("full");
    expect(cropForStep("not_in_the_graph", nodes)).toBe("full");
  });

  it("without the graph, reads the side from a zoom node's id", () => {
    expect(cropForStep("zoom_pneumothorax_left")).toBe("left");
    expect(cropForStep("zoom_lesion_right")).toBe("right");
    expect(cropForStep("assess_lung_left")).toBe("full");
    expect(cropForStep(undefined)).toBe("full");
  });
});

describe("regionForStep", () => {
  it("finds the region in assess and decide node ids", () => {
    expect(regionForStep("assess_lung_left")).toBe("lung_left");
    expect(regionForStep("decide_heart")).toBe("heart");
    expect(regionForStep("generate_report")).toBeNull();
    expect(regionForStep(null)).toBeNull();
  });
});
