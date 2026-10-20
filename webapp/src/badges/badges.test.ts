import { describe, expect, it } from "vitest";

import { backendBadge, statusBadge } from "./badges";

describe("backendBadge (W3: scripted runs are SIMULATED)", () => {
  it("shows SIMULATED for scripted backends", () => {
    expect(backendBadge("scripted")?.label).toBe("SIMULATED");
    expect(backendBadge("scripted")?.tone).toBe("simulated");
  });

  it("shows SIMULATED when the API flags the run simulated", () => {
    expect(backendBadge(null, true)?.label).toBe("SIMULATED");
  });

  it("shows nothing for real model backends", () => {
    expect(backendBadge("model")).toBeNull();
  });

  it("shows a missing backend kind as not recorded, never hidden", () => {
    expect(backendBadge(null)?.label).toBe("backend: not recorded");
    expect(backendBadge(undefined)?.label).toBe("backend: not recorded");
  });

  it("shows an unknown backend kind as unknown, never hidden", () => {
    const badge = backendBadge("replayed");

    expect(badge?.label).toBe("backend: unknown (replayed)");
    expect(badge?.tone).toBe("warning");
  });
});

describe("statusBadge (W3: draft graphs are DRAFT)", () => {
  it("shows DRAFT for draft graphs", () => {
    expect(statusBadge("draft")?.label).toBe("DRAFT");
    expect(statusBadge("draft")?.tone).toBe("draft");
  });

  it("shows nothing for frozen graphs", () => {
    expect(statusBadge("frozen")).toBeNull();
  });

  it("shows a missing or unknown status, never hidden", () => {
    expect(statusBadge(null)?.label).toBe("status: not recorded");
    expect(statusBadge("rejected")?.label).toBe("status: unknown (rejected)");
  });
});
