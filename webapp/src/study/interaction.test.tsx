// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import { RUN, SEED_ID, detail, scenario, type ScenarioName } from "../test-fixtures";
import { withRerun } from "../test-fixtures/rerun";
import { playbackSteps, stepLabel } from "./playback";
import { StudyView } from "./StudyView";
import type { StudySteps } from "./types";

// jsdom has no layout: React Flow needs these (its testing guide stubs them the same way).
beforeAll(() => {
  class ResizeObserverStub {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  }
  class DOMMatrixStub {
    m22 = 1;
  }
  Object.assign(globalThis, { ResizeObserver: ResizeObserverStub });
  Object.assign(globalThis, { DOMMatrixReadOnly: DOMMatrixStub });
  Object.defineProperty(SVGElement.prototype, "getBBox", {
    configurable: true,
    value: () => ({ x: 0, y: 0, width: 0, height: 0 }),
  });
});

afterEach(cleanup);

function show(name: ScenarioName, steps?: StudySteps) {
  const fixture = scenario(name);
  return render(
    <MemoryRouter>
      <StudyView
        detail={RUN.detail}
        study={fixture.study}
        steps={steps ?? fixture.steps}
        graph={{ status: "ok", data: detail(SEED_ID) }}
      />
    </MemoryRouter>,
  );
}

function panelTitle(): string {
  return within(screen.getByRole("region", { name: "Step panel" })).getByRole("heading", {
    level: 3,
  }).textContent;
}

function emphasis(container: HTMLElement, nodeId: string): string | null {
  const node = container.querySelector(`.react-flow__node[data-id="${nodeId}"] [data-emphasis]`);
  return node?.getAttribute("data-emphasis") ?? null;
}

describe("playback interaction", () => {
  it("moving the slider updates the step panel and the current node", () => {
    const { container } = show("normal");
    const sequence = playbackSteps(scenario("normal").steps.steps, 1);
    const index = sequence.findIndex((v) => v.record.node_id === "assess_pleura");

    fireEvent.change(screen.getByRole("slider", { name: "Step" }), {
      target: { value: String(index) },
    });

    expect(panelTitle()).toBe(stepLabel(sequence[index] as (typeof sequence)[number]));
    expect(emphasis(container, "assess_pleura")).toBe("current");
    expect(emphasis(container, "assess_heart")).not.toBe("current");
  });

  it("next, previous and the arrow keys move one step", () => {
    show("normal");
    const sequence = playbackSteps(scenario("normal").steps.steps, 1);
    const label = (i: number) => stepLabel(sequence[i] as (typeof sequence)[number]);

    expect(panelTitle()).toBe(label(0));
    fireEvent.click(screen.getByRole("button", { name: "Next step" }));
    expect(panelTitle()).toBe(label(1));
    fireEvent.keyDown(screen.getByRole("region", { name: "Playback" }), { key: "ArrowRight" });
    expect(panelTitle()).toBe(label(2));
    fireEvent.keyDown(screen.getByRole("region", { name: "Playback" }), { key: "ArrowLeft" });
    fireEvent.click(screen.getByRole("button", { name: "Previous step" }));
    expect(panelTitle()).toBe(label(0));
  });

  it("switching attempts plays that attempt; the final attempt is the default", () => {
    const rerun = withRerun(scenario("normal").steps);
    show("normal", rerun);
    const attempt = screen.getByRole("combobox", { name: "Attempt" });
    const slider = screen.getByRole("slider", { name: "Step" });

    expect((attempt as HTMLSelectElement).value).toBe("2");
    expect(slider.getAttribute("max")).toBe(String(playbackSteps(rerun.steps, 2).length - 1));
    expect(panelTitle()).toBe("study_start (attempt 2)");

    fireEvent.change(attempt, { target: { value: "1" } });
    expect(slider.getAttribute("max")).toBe(String(playbackSteps(rerun.steps, 1).length - 1));
    expect(panelTitle()).toBe("study_start (attempt 1)");
    expect(within(screen.getByRole("list", { name: "Steps" })).queryByText(/study_end/)).toBeNull();
  });
});

describe("report interaction", () => {
  it.fails("clicking a sentence highlights its cited entries and their source nodes", () => {
    const { container } = show("cardiomegaly-probable");
    const study = scenario("cardiomegaly-probable").study;
    const cited = study.final_state.report?.sentences?.find((s) => s.text === "No pneumothorax.");

    fireEvent.click(screen.getByRole("button", { name: "No pneumothorax." }));

    const marked = [...container.querySelectorAll('[data-entry-id][data-cited="true"]')].map((e) =>
      e.getAttribute("data-entry-id"),
    );
    expect(marked.sort()).toEqual([...(cited?.entry_ids ?? [])].sort());
    for (const node of ["assess_lung_right", "assess_lung_left", "assess_pleura"]) {
      expect(emphasis(container, node)).toBe("highlighted");
    }
    expect(emphasis(container, "assess_heart")).not.toBe("highlighted");

    fireEvent.click(screen.getByRole("button", { name: "Probable cardiomegaly." }));
    expect(emphasis(container, "assess_heart")).toBe("highlighted");
    expect(emphasis(container, "assess_pleura")).not.toBe("highlighted");
  });

  it.fails("selecting a report version shows that version's sentences", () => {
    show("cardiomegaly-probable");
    const versions = screen.getByRole("combobox", { name: "Report version" });

    expect(versions.querySelectorAll("option").length).toBe(
      scenario("cardiomegaly-probable").study.report_versions.length,
    );
  });
});
