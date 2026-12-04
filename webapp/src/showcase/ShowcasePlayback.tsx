import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { toElements } from "../graph/elements";
import { GraphCanvas } from "../graph/GraphCanvas";
import {
  pathHighlight,
  playbackSteps,
  regionStrip,
  stepLabel,
  type RegionCell,
} from "../study/playback";
import type { DemoCase } from "./types";
import { ImageViewer } from "./ImageViewer";
import { ReportBuilder } from "./ReportBuilder";
import { TerminalPanel } from "./TerminalPanel";
import styles from "./showcasePlayback.module.css";

export interface ShowcasePlaybackProps {
  demoCase: DemoCase;
}

const SPEEDS = [0.5, 1, 2, 4] as const;

function regionForStep(nodeId: string | null | undefined): string | null {
  if (nodeId == null) return null;
  const lower = nodeId.toLowerCase();
  const regions = [
    "airway_mediastinum",
    "lung_right",
    "lung_left",
    "pleura",
    "heart",
    "bones_soft_tissue",
    "devices",
  ];
  return regions.find((r) => lower.includes(r)) ?? null;
}

function cropForStep(nodeId: string | null | undefined): "full" | "left" | "right" {
  if (nodeId == null) return "full";
  const lower = nodeId.toLowerCase();
  if (lower.includes("zoom_left") || lower.includes("crop_left")) return "left";
  if (lower.includes("zoom_right") || lower.includes("crop_right")) return "right";
  return "full";
}

function delayForStep(hasCalls: boolean, speed: number): number {
  const base = hasCalls ? 2500 : 800;
  return base / speed;
}

const REGION_STATUS_CLASS: Record<string, string | undefined> = {
  pending: styles.regionPending,
  assessed: styles.regionAssessed,
  not_assessed: styles.regionNotAssessed,
  absent: styles.regionAbsent,
};

function RegionStrip({ cells, activeRegion }: { cells: RegionCell[]; activeRegion: string | null }) {
  return (
    <div className={styles.regions}>
      {cells.map((c) => {
        const active = c.region === activeRegion;
        const cls = active ? styles.regionActive : (REGION_STATUS_CLASS[c.status] ?? "");
        return (
          <span key={c.region} className={`${styles.regionPill ?? ""} ${cls ?? ""}`}>
            {c.region.replace(/_/g, " ")}
          </span>
        );
      })}
    </div>
  );
}

export function ShowcasePlayback({ demoCase }: ShowcasePlaybackProps) {
  const { graph, study, steps, images } = demoCase;
  const coverage = graph.graph.coverage_list;

  const finalAttempt = steps.final_attempt ?? 1;
  const sequence = useMemo(() => playbackSteps(steps.steps, finalAttempt), [steps, finalAttempt]);

  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<number>(1);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const view = sequence[position];
  const nodeId = view?.record.kind === "node" ? (view.record.node_id ?? null) : null;
  const activeRegion = regionForStep(nodeId);
  const crop = cropForStep(nodeId);
  const cells = regionStrip(view?.state_after ?? null, coverage);

  const pathNodes = useMemo(
    () => sequence.slice(0, position + 1).flatMap((v) =>
      v.record.kind === "node" && v.record.node_id ? [v.record.node_id] : [],
    ),
    [sequence, position],
  );

  const elements = useMemo(() => toElements(graph.graph), [graph]);
  const highlight = useMemo(
    () => pathHighlight(graph.graph, pathNodes),
    [graph, pathNodes],
  );

  const advance = useCallback(() => {
    setPosition((prev) => {
      if (prev >= sequence.length - 1) {
        setPlaying(false);
        return prev;
      }
      return prev + 1;
    });
  }, [sequence.length]);

  useEffect(() => {
    if (!playing) {
      if (timerRef.current != null) clearTimeout(timerRef.current);
      return;
    }
    const hasCalls = (sequence[position]?.calls.length ?? 0) > 0;
    const delay = delayForStep(hasCalls, speed);
    timerRef.current = setTimeout(advance, delay);
    return () => {
      if (timerRef.current != null) clearTimeout(timerRef.current);
    };
  }, [playing, position, speed, sequence, advance]);

  const togglePlay = () => {
    if (position >= sequence.length - 1) {
      setPosition(0);
      setPlaying(true);
    } else {
      setPlaying((p) => !p);
    }
  };

  return (
    <div>
      {/* Controls */}
      <div className={styles.controls}>
        <button
          type="button"
          className={styles.playBtn}
          onClick={togglePlay}
          aria-label={playing ? "Pause" : "Play"}
        >
          {playing ? "⏸" : "▶"}
        </button>
        <input
          type="range"
          className={styles.slider}
          min={0}
          max={Math.max(sequence.length - 1, 0)}
          value={position}
          onChange={(e) => {
            setPosition(Number(e.target.value));
            setPlaying(false);
          }}
          aria-label="Step position"
        />
        <span className={styles.stepCounter}>
          {position + 1} / {sequence.length}
        </span>
        {SPEEDS.map((s) => (
          <button
            key={s}
            type="button"
            className={`${styles.speedBtn ?? ""} ${s === speed ? (styles.speedActive ?? "") : ""}`}
            onClick={() => { setSpeed(s); }}
          >
            {s}x
          </button>
        ))}
      </div>

      {view != null && (
        <div className={styles.stepInfo}>
          {stepLabel(view)}
          {view.record.outcome != null && view.record.outcome !== "ok"
            ? ` · ${view.record.outcome}`
            : ""}
        </div>
      )}

      <RegionStrip cells={cells} activeRegion={activeRegion} />

      {/* Main layout */}
      <div className={styles.layout}>
        <div className={styles.imagePane}>
          <ImageViewer images={images} activeRegion={activeRegion} crop={crop} />
          {view != null && (
            <TerminalPanel calls={view.calls} isAnimating={playing} />
          )}
        </div>

        <div className={styles.graphPane}>
          <GraphCanvas
            nodes={elements.nodes}
            edges={elements.edges}
            highlight={highlight}
            current={nodeId}
          />
        </div>

        <div className={styles.reportPane}>
          <ReportBuilder
            study={study}
            visibleStepIndex={position}
            totalSteps={sequence.length}
          />
        </div>
      </div>
    </div>
  );
}
