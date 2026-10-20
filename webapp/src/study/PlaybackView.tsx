import { useMemo, useState, type KeyboardEvent } from "react";

import { toElements } from "../graph/elements";
import { GraphCanvas } from "../graph/GraphCanvas";
import type { GraphDetail, Highlight } from "../graph/types";
import { AsyncView } from "../ui/AsyncView";
import type { AsyncState } from "../ui/useAsync";
import {
  attemptsOf,
  pathHighlight,
  playbackSteps,
  stateBefore,
  stepKey,
  stepLabel,
  type ConflictClasses,
} from "./playback";
import { StepPanel } from "./StepPanel";
import local from "./study.module.css";
import type { StudySteps } from "./types";

export interface PlaybackProps {
  steps: StudySteps;
  graph: AsyncState<GraphDetail>;
  coverage: string[];
  conflicts: ConflictClasses;
  /** Overrides the path highlight (the report view's cited source nodes). */
  highlight: Highlight | null;
  initialStep?: string;
}

function initialPosition(steps: StudySteps, initialStep: string | undefined) {
  const attempts = attemptsOf(steps.steps);
  const fallback = steps.final_attempt ?? attempts.at(-1) ?? 1;
  for (const attempt of attempts) {
    const index = playbackSteps(steps.steps, attempt).findIndex((v) => stepKey(v) === initialStep);
    if (index >= 0) return { attempt, index };
  }
  return { attempt: fallback, index: 0 };
}

/** Step playback (design §3.4): the graph with the attempt's path, a step slider with
 * previous/next and the arrow keys, the attempt selector, the step list and the panel. */
export function Playback({
  steps,
  graph,
  coverage,
  conflicts,
  highlight,
  initialStep,
}: PlaybackProps) {
  const start = initialPosition(steps, initialStep);
  const [attempt, setAttempt] = useState(start.attempt);
  const [index, setIndex] = useState(start.index);
  const attempts = useMemo(() => attemptsOf(steps.steps), [steps]);
  const sequence = useMemo(() => playbackSteps(steps.steps, attempt), [steps, attempt]);
  const position = Math.min(index, Math.max(sequence.length - 1, 0));
  const view = sequence[position];

  const move = (to: number) => { setIndex(Math.max(0, Math.min(sequence.length - 1, to))); };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "ArrowRight") move(position + 1);
    else if (event.key === "ArrowLeft") move(position - 1);
    else return;
    event.preventDefault();
  };
  const pathNodes = useMemo(
    () => sequence.flatMap((v) => (v.record.kind === "node" && v.record.node_id ? [v.record.node_id] : [])),
    [sequence],
  );

  return (
    <section aria-label="Playback" className={local.playback} tabIndex={0} onKeyDown={onKeyDown}>
      <div>
        <AsyncView state={graph}>
          {(g) => (
            <PlaybackCanvas
              detail={g}
              pathNodes={pathNodes}
              current={view?.record.kind === "node" ? (view.record.node_id ?? null) : null}
              highlight={highlight}
            />
          )}
        </AsyncView>
        <div className={local.controls}>
          <label>
            Attempt{" "}
            <select
              aria-label="Attempt"
              value={attempt}
              onChange={(e) => {
                setAttempt(Number(e.target.value));
                setIndex(0);
              }}
            >
              {attempts.map((a) => (
                <option key={a} value={a}>
                  {a}
                  {a === steps.final_attempt ? " (final)" : ""}
                </option>
              ))}
            </select>
          </label>
          <button type="button" aria-label="Previous step" onClick={() => { move(position - 1); }} disabled={position === 0}>
            ◀
          </button>
          <input
            type="range"
            aria-label="Step"
            min={0}
            max={Math.max(sequence.length - 1, 0)}
            value={position}
            onChange={(e) => { move(Number(e.target.value)); }}
          />
          <button
            type="button"
            aria-label="Next step"
            onClick={() => { move(position + 1); }}
            disabled={position >= sequence.length - 1}
          >
            ▶
          </button>
          <span>
            {position + 1} / {sequence.length}
          </span>
        </div>
        <ol className={local.steps} aria-label="Steps">
          {sequence.map((v, i) => (
            <li key={stepKey(v)} className={i === position ? local.activeStep : ""}>
              <button type="button" onClick={() => { move(i); }} aria-current={i === position ? "step" : undefined}>
                {stepLabel(v)}
                {v.record.outcome !== null && v.record.outcome !== "ok" ? ` (${v.record.outcome})` : ""}
              </button>
            </li>
          ))}
        </ol>
      </div>
      {view !== undefined && (
        <StepPanel
          view={view}
          before={stateBefore(sequence, position)}
          coverage={coverage}
          conflicts={conflicts}
        />
      )}
    </section>
  );
}

function PlaybackCanvas({
  detail,
  pathNodes,
  current,
  highlight,
}: {
  detail: GraphDetail;
  pathNodes: string[];
  current: string | null;
  highlight: Highlight | null;
}) {
  const elements = useMemo(() => toElements(detail.graph), [detail]);
  const path = useMemo(() => pathHighlight(detail.graph, pathNodes), [detail, pathNodes]);
  return (
    <GraphCanvas
      nodes={elements.nodes}
      edges={elements.edges}
      highlight={highlight ?? path}
      current={current}
    />
  );
}
