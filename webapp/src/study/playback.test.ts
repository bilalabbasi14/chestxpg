import { describe, expect, it } from "vitest";

import { RUN, SEED_ID, detail, scenario } from "../test-fixtures";
import { withRerun } from "../test-fixtures/rerun";
import {
  attemptsOf,
  conflictClasses,
  conflictRows,
  conflictTone,
  entryRow,
  evidenceDiff,
  failureRows,
  noStepsNotice,
  pathHighlight,
  playbackSteps,
  regionStrip,
  replayWarning,
  stateBefore,
  stepKey,
  stepLabel,
} from "./playback";
import type { StateDelta, StepView } from "./types";

const COVERAGE = detail(SEED_ID).graph.coverage_list;

function steps(name: Parameters<typeof scenario>[0] = "normal"): StepView[] {
  return scenario(name).steps.steps;
}

function at(views: StepView[], nodeId: string): StepView {
  const found = views.find((v) => v.record.node_id === nodeId);
  if (found === undefined) throw new Error(`no step for ${nodeId}`);
  return found;
}

function delta(view: StepView, patch: Partial<StateDelta>): StepView {
  return { ...view, record: { ...view.record, delta: { ...view.record.delta, ...patch } } };
}

describe("playbackSteps (decision 0013: study_start, node, study_end per attempt)", () => {
  it("plays the final attempt from study_start through the path to study_end", () => {
    const study = scenario("normal").study;
    const sequence = playbackSteps(steps(), 1);

    expect(sequence[0]?.record.kind).toBe("study_start");
    expect(sequence.at(-1)?.record.kind).toBe("study_end");
    expect(sequence.slice(1, -1).map((v) => v.record.node_id)).toEqual(
      study.path.map((p) => p.node_id),
    );
  });

  it("orders by attempt, then kind, then step, whatever the input order", () => {
    const rerun = withRerun(scenario("normal").steps);
    const shuffled = [...rerun.steps].reverse();

    expect(attemptsOf(shuffled)).toEqual([1, 2]);
    const first = playbackSteps(shuffled, 1);
    expect(first[0]?.record.kind).toBe("study_start");
    expect(first.every((v) => v.record.attempt === 1)).toBe(true);
    expect(first.some((v) => v.record.kind === "study_end")).toBe(false);
    expect(first.slice(1).map((v) => v.record.step)).toEqual([0, 1, 2, 3, 4, 5, 6, 7]);

    const second = playbackSteps(shuffled, 2);
    expect(second[0]?.record.kind).toBe("study_start");
    expect(second[1]?.record.kind).toBe("node"); // study_start and node 0 share step 0
    expect(second[1]?.record.step).toBe(0);
    expect(second.at(-1)?.record.kind).toBe("study_end");
    const nodeSteps = second.filter((v) => v.record.kind === "node").map((v) => v.record.step);
    expect(nodeSteps).toEqual([...nodeSteps].sort((a, b) => a - b));
  });

  it("keys and labels steps by attempt, kind and step", () => {
    const sequence = playbackSteps(steps("consolidation-right-indeterminate"), 1);
    const decide = at(sequence, "decide_lung_right");

    expect(new Set(sequence.map(stepKey)).size).toBe(sequence.length);
    expect(stepKey(decide)).toBe(`1:node:${String(decide.record.step)}`);
    expect(stepLabel(sequence[0] as StepView)).toBe("study_start (attempt 1)");
    expect(stepLabel(decide)).toBe(`step ${String(decide.record.step)} · decide_lung_right`);
    expect(stepLabel(sequence.at(-1) as StepView)).toBe("study_end");
  });

  it("takes the state before a step from the previous step", () => {
    const sequence = playbackSteps(steps(), 1);

    expect(stateBefore(sequence, 0)).toBeNull();
    expect(stateBefore(sequence, 3)).toEqual(sequence[2]?.state_after);
  });
});

describe("evidenceDiff", () => {
  it("lists the entries a region read added, with every display field", () => {
    const sequence = playbackSteps(steps(), 1);
    const index = sequence.findIndex((v) => v.record.node_id === "assess_lung_right");
    const diff = evidenceDiff(sequence[index] as StepView, stateBefore(sequence, index));

    expect(diff.added.map((r) => r.concept).sort()).toEqual(["CONSOLIDATION", "PNEUMOTHORAX"]);
    expect(diff.added[0]).toMatchObject({
      assertion: "absent",
      side: "right",
      zone: "n/a",
      region: "lung_right",
      source_node: "assess_lung_right",
      support: "none",
    });
    expect(diff.changed).toEqual([]);
    expect(diff.removed).toEqual([]);
  });

  it("shows a zoom's support as a change with before and after", () => {
    const sequence = playbackSteps(steps("effusion-left-indeterminate"), 1);
    const index = sequence.findIndex((v) => v.record.node_id === "zoom_effusion_left");
    const diff = evidenceDiff(sequence[index] as StepView, stateBefore(sequence, index));
    const change = diff.changed.find((c) => c.after.concept === "PLEURAL_EFFUSION");

    expect(change?.fields).toContain("support");
    expect(change?.before.support).toBe("none");
    expect(change?.after.support).toBe("vlm_crop disagrees (present_definite, left)");
  });

  it("shows removed entries from the state before, or the bare ID if unknown", () => {
    const sequence = playbackSteps(steps(), 1);
    const before = sequence.at(-2)?.state_after ?? null;
    const first = before?.evidence?.[0];
    const known = first?.entry_id ?? "";
    const view = delta(sequence.at(-1) as StepView, { evidence_removed: [known, "ghost"] });
    const diff = evidenceDiff(view, before);

    expect(diff.removed[0]).toMatchObject({ entry_id: known, concept: first?.concept });
    expect(diff.removed[1]).toEqual({ entry_id: "ghost", missing: true });
  });

  it("formats support with source, agreement, assertion and side", () => {
    const entry = (scenario("effusion-left-indeterminate").study.final_state.evidence ?? []).find(
      (e) => e.concept === "PLEURAL_EFFUSION",
    );
    if (entry === undefined) throw new Error("no effusion entry");

    // the zoom read present_definite on an indeterminate entry: a different polarity, so
    // the logged support disagrees (decision 0010)
    expect(entryRow(entry).support).toBe("vlm_crop disagrees (present_definite, left)");
  });

  it("formats neutral support, which neither agrees nor disagrees", () => {
    const entry = (scenario("effusion-left-indeterminate").study.final_state.evidence ?? []).find(
      (e) => e.concept === "PLEURAL_EFFUSION",
    );
    if (entry === undefined) throw new Error("no effusion entry");
    const neutral = {
      ...entry,
      support: [{ source: "classifier" as const, agrees: null, assertion: "absent" as const }],
    };

    // a classifier reading on an indeterminate entry (V7-12)
    expect(entryRow(neutral).support).toBe("classifier neutral (absent)");
  });
});

describe("regionStrip", () => {
  it("shows every region pending at study_start, in coverage order", () => {
    const sequence = playbackSteps(steps(), 1);
    const strip = regionStrip(sequence[0]?.state_after ?? null, COVERAGE);

    expect(strip.map((c) => c.region)).toEqual(COVERAGE);
    expect(strip.every((c) => c.status === "pending")).toBe(true);
  });

  it("follows the reads step by step", () => {
    const sequence = playbackSteps(steps(), 1);
    const after = at(sequence, "assess_lung_right").state_after;
    const strip = regionStrip(after, COVERAGE);

    expect(strip.find((c) => c.region === "lung_right")?.status).toBe("assessed");
    expect(strip.find((c) => c.region === "heart")?.status).toBe("pending");
    expect(regionStrip(sequence.at(-1)?.state_after ?? null, COVERAGE).map((c) => c.status)).toEqual(
      COVERAGE.map(() => "assessed"),
    );
  });

  it("marks a region missing from the state as absent", () => {
    expect(regionStrip(null, ["heart"])).toEqual([{ region: "heart", status: "absent" }]);
  });
});

describe("conflicts (decision 0011: advisory vs resolved)", () => {
  it("takes the classes from the run summary", () => {
    const classes = conflictClasses(RUN.detail.summary);

    expect(classes.resolved.has("support_disagreement")).toBe(true);
    expect(classes.advisory.has("support_disagreement")).toBe(false);
    expect(conflictTone("support_disagreement", classes)).toBe("resolved");
    expect(conflictTone("never_seen", classes)).toBe("unclassified");
    expect(
      conflictTone("llm_flag", { advisory: new Set(["llm_flag"]), resolved: new Set() }),
    ).toBe("advisory");
  });

  it("labels added and updated conflicts with their tone", () => {
    const view = delta(steps()[3] as StepView, {
      conflicts_added: [{ entry_ids: ["e1"], type: "llm_flag", status: "open" }],
      conflicts_updated: [
        {
          index: 0,
          before: { entry_ids: ["e2"], type: "support_disagreement", status: "open" },
          after: { entry_ids: ["e2"], type: "support_disagreement", status: "downgraded" },
        },
      ],
    });
    const rows = conflictRows(view, {
      advisory: new Set(["llm_flag"]),
      resolved: new Set(["support_disagreement"]),
    });

    expect(rows).toEqual([
      {
        change: "added",
        type: "llm_flag",
        status: "open",
        before_status: null,
        entry_ids: ["e1"],
        tone: "advisory",
      },
      {
        change: "updated",
        type: "support_disagreement",
        status: "downgraded",
        before_status: "open",
        entry_ids: ["e2"],
        tone: "resolved",
      },
    ]);
  });
});

describe("failureRows", () => {
  it("lists failures added with code, cause and detail", () => {
    const view = delta(steps()[3] as StepView, {
      failures_added: [
        {
          at: 0,
          record: { step: 3, node_id: "final_check", code: "forced_template", detail: "x", cause: "final_check" },
        },
      ],
    });

    expect(failureRows(view)).toEqual([
      { at: 0, code: "forced_template", cause: "final_check", node_id: "final_check", step: 3, detail: "x" },
    ]);
  });
});

describe("pathHighlight", () => {
  it("highlights the path's nodes and edges, following consecutive side trips", () => {
    const study = scenario("pneumothorax-side-unspecified").study;
    const highlight = pathHighlight(
      detail(SEED_ID).graph,
      study.path.map((p) => p.node_id),
    );

    expect(highlight.edges).toEqual(
      expect.arrayContaining([
        "assess_pleura->zoom_pneumothorax_left#0",
        "assess_pleura->zoom_pneumothorax_right#0",
        "zoom_pneumothorax_right->decide_pleura#0",
      ]),
    );
    expect(highlight.edges).not.toContain("zoom_pneumothorax_left->decide_pleura#0");
    expect(new Set(highlight.nodes)).toEqual(new Set(study.path.map((p) => p.node_id)));
  });
});

describe("notices", () => {
  it("warns when the replayed final state does not match the logged one", () => {
    const ok = scenario("normal").steps;

    expect(replayWarning(ok)).toBeNull();
    expect(replayWarning({ ...ok, replay_matches_final: false })).toMatch(/does not match/);
    expect(replayWarning({ ...ok, replay_error: "replay_mismatch: x" })).toContain(
      "replay_mismatch: x",
    );
  });

  it("says when there are no step records, with the API's note", () => {
    const ok = scenario("normal").steps;
    const none = { ...ok, available: false, steps: [], note: "This run has no steps.jsonl." };

    expect(noStepsNotice(ok)).toBeNull();
    expect(noStepsNotice(none)).toContain("This run has no steps.jsonl.");
  });
});
