import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";

import type { GraphDetail } from "../graph/types";
import { DISCLAIMER } from "../shell/DisclaimerBar";
import { Layout } from "../shell/Layout";
import { RUN, SEED_ID, detail, scenario, type ScenarioName } from "../test-fixtures";
import type { AsyncState } from "../ui/useAsync";
import { playbackSteps, stepKey } from "./playback";
import { StudyView } from "./StudyView";
import type { StudySteps } from "./types";

function inShell(page: ReactNode): string {
  return renderToStaticMarkup(
    <MemoryRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="*" element={page} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

const GRAPH: AsyncState<GraphDetail> = { status: "ok", data: detail(SEED_ID) };

function page(name: ScenarioName, options: { steps?: StudySteps; at?: string } = {}): string {
  const { study, steps } = scenario(name);
  const shown = options.steps ?? steps;
  const initial = options.at;
  return inShell(
    <StudyView
      detail={RUN.detail}
      study={study}
      steps={shown}
      graph={GRAPH}
      {...(initial === undefined ? {} : { initialStep: initial })}
    />,
  );
}

/** The step list's text (the ordered list labelled "Steps"). */
function stepList(html: string): string {
  const match = /<ol[^>]*aria-label="Steps"[^>]*>(.*?)<\/ol>/s.exec(html);
  if (match?.[1] === undefined) throw new Error("no step list");
  return match[1];
}

function keyOf(name: ScenarioName, nodeId: string): string {
  const view = playbackSteps(scenario(name).steps.steps, 1).find((v) => v.record.node_id === nodeId);
  if (view === undefined) throw new Error(`no ${nodeId} step in ${name}`);
  return stepKey(view);
}

describe("study page, server-rendered", () => {
  it("shows the disclaimer, the header and the SIMULATED badge", () => {
    const { study, study_hash } = scenario("normal");
    const html = page("normal");

    expect(html).toContain(DISCLAIMER);
    expect(html).toContain("SIMULATED");
    expect(html).toContain(`title="${study_hash}"`);
    expect(html).toContain(`href="/runs/${RUN.run}"`);
    expect(html).toContain(`href="/graphs/${study.graph_id}"`);
    expect(html).toContain(String(study.totals.calls));
    expect(html).toContain("Calls used");
    expect(html).toContain("Study normal");
    expect(html).toContain("Attempts");
  });

  it("names the Report and Step panel regions (landmarks the e2e test and screen readers use)", () => {
    const html = page("consolidation-right-indeterminate");

    expect(html).toMatch(/<section[^>]*aria-label="Report"/);
    expect(html).toMatch(/<section[^>]*aria-label="Step panel"/);
  });

  it("starts at the final attempt's study_start with every region pending", () => {
    const html = page("normal");

    expect(html).toContain("study_start (attempt 1)");
    expect(html).toContain('data-region="lung_right" data-status="pending"');
    expect(html).not.toContain('data-status="assessed"');
  });

  it("left effusion: only the left effusion zoom is a step", () => {
    const steps = stepList(page("effusion-left-indeterminate"));

    expect(steps).toContain("zoom_effusion_left");
    expect(steps).not.toContain("zoom_effusion_right");
    expect(steps).not.toContain("zoom_pneumothorax");
  });

  it("pneumothorax with unspecified side: both pneumothorax zooms are steps", () => {
    const steps = stepList(page("pneumothorax-side-unspecified"));

    expect(steps).toContain("zoom_pneumothorax_left");
    expect(steps).toContain("zoom_pneumothorax_right");
  });

  it("consolidation: the DECIDE step shows advice, choice and adherence", () => {
    const name = "consolidation-right-indeterminate";
    const html = page(name, { at: keyOf(name, "decide_lung_right") });

    expect(html).toContain("Re-read on the crop.");
    expect(html).toContain("suggested action: zoom_consolidation_right");
    expect(html).toContain("chosen action: zoom_consolidation_right");
    expect(html).toContain("adherence: yes");
    expect(html).toContain("discarded advice: no");
    expect(html).toContain("zoom_consolidation_right, proceed"); // admissible actions
    expect(stepList(html)).toContain("zoom_consolidation_right");
  });

  it("cardiomegaly: the second read is a step with its classifier call", () => {
    const name = "cardiomegaly-probable";
    const html = page(name, { at: keyOf(name, "second_read_heart") });

    expect(stepList(html)).toContain("second_read_heart");
    expect(html).toContain("second_read_v1");
  });

  it("shows a step's calls with the full raw output", () => {
    const name = "normal";
    const view = playbackSteps(scenario(name).steps.steps, 1).find(
      (v) => v.record.node_id === "assess_heart",
    );
    const call = view?.calls[0];
    const html = page(name, { at: keyOf(name, "assess_heart") });

    expect(html).toContain("assess_region:heart");
    expect(html).toContain("<details");
    expect(html).toContain(String(call?.raw_output).replace(/"/g, "&quot;"));
  });

  it("shows the report with tagged sentences and the final checks", () => {
    const html = page("cardiomegaly-probable");

    expect(html).toContain("Probable cardiomegaly.");
    expect(html).toContain("finding");
    expect(html).toContain("negative");
    expect(html).toContain("negative_provenance");
  });

  it("warns visibly when the replayed final state does not match", () => {
    const steps = { ...scenario("normal").steps, replay_matches_final: false };
    const html = page("normal", { steps });

    expect(html).toContain('role="alert"');
    expect(html).toContain("does not match");
  });

  it("without step records shows the path and the final state, with a notice", () => {
    const { study } = scenario("normal");
    const steps: StudySteps = {
      ...scenario("normal").steps,
      available: false,
      steps: [],
      note: "This run has no steps.jsonl (log schema 1).",
    };
    const html = page("normal", { steps });

    expect(html).toContain("This run has no steps.jsonl (log schema 1).");
    expect(html).toMatch(/<section[^>]*aria-label="Path"/);
    for (const step of study.path) expect(html).toContain(step.node_id);
    expect(html).toContain("No cardiomegaly."); // the final report
    expect(html).toContain('data-region="heart" data-status="assessed"'); // the final state
    expect(html).not.toContain('aria-label="Step"');
  });
});
