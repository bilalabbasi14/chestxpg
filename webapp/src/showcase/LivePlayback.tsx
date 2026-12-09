import { useState } from "react";

import type { CallRecord, DecisionRecord } from "../study/types";
import { ImageCredit } from "./ImageCredit";
import { ImageViewer } from "./ImageViewer";
import styles from "./live.module.css";
import { useLiveImages } from "./liveImages";
import { LiveReport } from "./LiveReport";
import { useLiveMode } from "./liveMode";
import { SCENARIOS, scenarioImages } from "./liveScenarios";
import { cropForStep, regionForStep } from "./stepFocus";
import type { LiveStep } from "./useLiveStream";
import { useLiveStream } from "./useLiveStream";

function kindClass(kind: string): string {
  if (kind === "study_start") return styles.kindStudyStart ?? "";
  if (kind === "study_end") return styles.kindStudyEnd ?? "";
  return styles.kindNode ?? "";
}

function statusDotClass(status: string): string {
  if (status === "running" || status === "starting") return styles.dotRunning ?? "";
  if (status === "completed") return styles.dotCompleted ?? "";
  if (status === "error") return styles.dotError ?? "";
  return styles.dotIdle ?? "";
}

function CallDetail({ call }: { call: CallRecord }) {
  return (
    <div className={styles.detailSection}>
      <dl className={styles.kv}>
        <dt>Template</dt>
        <dd>{call.template_id}</dd>
        <dt>Model</dt>
        <dd>{call.model_id}</dd>
        <dt>Tokens in</dt>
        <dd>{call.tokens_in}</dd>
        <dt>Tokens out</dt>
        <dd>{call.tokens_out}</dd>
      </dl>
      <details>
        <summary style={{ fontSize: "0.78rem", cursor: "pointer", color: "#475467" }}>
          Raw output
        </summary>
        <pre className={styles.raw}>{call.raw_output}</pre>
      </details>
    </div>
  );
}

function DecisionDetail({ decision }: { decision: DecisionRecord }) {
  return (
    <div className={styles.detailSection}>
      <dl className={styles.kv}>
        <dt>Chosen action</dt>
        <dd>{decision.chosen_action}</dd>
        {decision.advice_text !== "" && (
          <>
            <dt>Advice</dt>
            <dd>{decision.advice_text}</dd>
          </>
        )}
        {decision.adherence != null && (
          <>
            <dt>Adherence</dt>
            <dd>{decision.adherence ? "yes" : "no"}</dd>
          </>
        )}
      </dl>
    </div>
  );
}

function StepDetail({ step }: { step: LiveStep }) {
  const { record, calls, decisions } = step;
  return (
    <div className={styles.detailBody}>
      <div className={styles.detailSection}>
        <p className={styles.detailLabel}>Node</p>
        <p className={styles.detailValue}>{record.node_id}</p>
      </div>
      <div className={styles.detailSection}>
        <dl className={styles.kv}>
          <dt>Kind</dt>
          <dd>{record.kind}</dd>
          {record.outcome != null && (
            <>
              <dt>Outcome</dt>
              <dd>{record.outcome}</dd>
            </>
          )}
          <dt>Calls used</dt>
          <dd>{record.calls_used}</dd>
          <dt>Budget remaining</dt>
          <dd>{record.budget_remaining}</dd>
        </dl>
      </div>
      {Object.keys(record.delta).length > 0 && (
        <div className={styles.detailSection}>
          <p className={styles.detailLabel}>State delta</p>
          <pre className={styles.raw}>{JSON.stringify(record.delta, null, 2)}</pre>
        </div>
      )}
      {calls.length > 0 && (
        <div className={styles.detailSection}>
          <p className={styles.detailLabel}>VLM calls ({calls.length})</p>
          {calls.map((c, i) => (
            <CallDetail key={i} call={c} />
          ))}
        </div>
      )}
      {decisions.length > 0 && (
        <div className={styles.detailSection}>
          <p className={styles.detailLabel}>Decisions ({decisions.length})</p>
          {decisions.map((d, i) => (
            <DecisionDetail key={i} decision={d} />
          ))}
        </div>
      )}
    </div>
  );
}

export function LivePlayback() {
  const liveMode = useLiveMode();
  const [stream, actions] = useLiveStream();
  const [scenario, setScenario] = useState("normal");
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null);
  const modelImages = useLiveImages(liveMode.backendType === "model");
  const [imageChoice, setImageChoice] = useState<string | null>(null);
  // with a real model: the chosen image, else the first by name (null: the server's first)
  const imageRef = imageChoice ?? modelImages[0]?.ref ?? null;

  if (liveMode.checking) {
    return (
      <div className={styles.page}>
        <h1 className={styles.title}>Live Demo</h1>
        <p className={styles.subtitle}>Checking backend availability...</p>
      </div>
    );
  }

  if (!liveMode.available) {
    return (
      <div className={styles.page}>
        <h1 className={styles.title}>Live Demo</h1>
        <div className={styles.unavailable}>
          <h3>Backend Not Available</h3>
          <p>{liveMode.message}</p>
          <p>
            Live inference requires the ChestXPG server running with{" "}
            <code
              style={{
                background: "#f2f4f7",
                padding: "0.1rem 0.3rem",
                borderRadius: "0.2rem",
              }}
            >
              --live
            </code>{" "}
            flag. In the meantime, explore the{" "}
            <a href="/demo" style={{ color: "#1e3a8a" }}>
              pre-recorded demo cases
            </a>{" "}
            for a full walkthrough of the pipeline.
          </p>
        </div>
      </div>
    );
  }

  const isRunning = stream.status === "running" || stream.status === "starting";
  const isDone = stream.status === "completed" || stream.status === "error" || stream.status === "cancelled";
  const activeStep = selectedIdx != null ? stream.steps[selectedIdx] : null;

  const isModel = liveMode.backendType === "model";
  // Scripted scenarios replay the demo cases, so they show the case image; a real model reads
  // an image from the server's images folder, which the API does not serve.
  const images = isModel ? null : scenarioImages(scenario);
  const focusStep = activeStep ?? stream.steps[stream.steps.length - 1] ?? null;
  const focusNode = focusStep?.record.kind === "node" ? (focusStep.record.node_id ?? null) : null;

  return (
    <div className={styles.page}>
      <h1 className={styles.title}>
        Live Demo
        <span
          className={styles.backendBadge}
          style={{ background: isModel ? "#dcfce7" : "#dbeafe", color: isModel ? "#166534" : "#1e40af" }}
        >
          {isModel ? `Real VLM — ${liveMode.modelId ?? "model"}` : "Scripted backends"}
        </span>
      </h1>
      <p className={styles.subtitle}>
        {isModel
          ? "Run arm D as it ran on TEST (the frozen seed-v1 graph) with a real VLM. Choose an image and watch the executor process each graph node in real time."
          : "Run the full Arm D procedural graph pipeline with scripted backends. Select a scenario and watch the executor process each graph node in real time."}
        {isModel && " The model reads the chosen image from the server's images folder; it is not shown here."}
      </p>

      <div className={styles.setup}>
        {isModel ? (
          <div className={styles.scenarioSelect}>
            <label htmlFor="image">Image</label>
            <select
              id="image"
              value={imageRef ?? ""}
              disabled={isRunning || modelImages.length === 0}
              onChange={(e) => { setImageChoice(e.target.value); }}
            >
              {modelImages.length === 0 && <option value="">Server's first image</option>}
              {modelImages.map((image) => (
                <option key={image.ref} value={image.ref}>
                  {image.name}
                </option>
              ))}
            </select>
          </div>
        ) : (
          <div className={styles.scenarioSelect}>
            <label htmlFor="scenario">Scenario</label>
            <select
              id="scenario"
              value={scenario}
              disabled={isRunning}
              onChange={(e) => { setScenario(e.target.value); }}
            >
              {SCENARIOS.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          </div>
        )}

        {stream.status === "idle" && (
          <button
            type="button"
            className={styles.btnPrimary}
            onClick={() => { actions.start(scenario, isModel ? imageRef : null); }}
          >
            Run Pipeline
          </button>
        )}
        {isRunning && (
          <button
            type="button"
            className={styles.btnDanger}
            onClick={() => { actions.cancel(); }}
          >
            Cancel
          </button>
        )}
        {isDone && (
          <button
            type="button"
            className={styles.btnSecondary}
            onClick={() => {
              setSelectedIdx(null);
              actions.reset();
            }}
          >
            Reset
          </button>
        )}
      </div>

      <div className={images != null ? styles.liveLayout : undefined}>
      {images != null && (
        <div className={styles.imageColumn}>
          <ImageViewer
            images={images}
            activeRegion={regionForStep(focusNode)}
            crop={cropForStep(focusNode)}
          />
          <ImageCredit />
        </div>
      )}
      <div className={styles.mainColumn}>
      {stream.status === "idle" && images != null && (
        <p className={styles.idleHint}>
          Press Run Pipeline to replay this scenario. The image follows the step being run, and
          switches to a hemithorax crop on zoom steps.
        </p>
      )}
      {stream.status !== "idle" && (
        <>
          <div className={styles.statusBar}>
            <span className={`${styles.statusDot ?? ""} ${statusDotClass(stream.status)}`} />
            <span className={styles.statusText}>{stream.message}</span>
            <span className={styles.statusCount}>
              {stream.steps.length} step{stream.steps.length !== 1 ? "s" : ""}
            </span>
          </div>

          <div className={styles.execGrid}>
            <div className={styles.card}>
              <div className={styles.cardHeader}>Steps</div>
              <div className={styles.cardBody}>
                {stream.steps.length === 0 ? (
                  <p
                    style={{
                      padding: "1.5rem",
                      textAlign: "center",
                      color: "#667085",
                      fontStyle: "italic",
                    }}
                  >
                    Waiting for first step...
                  </p>
                ) : (
                  <ol className={styles.stepList}>
                    {stream.steps.map((step, i) => (
                      <li
                        key={i}
                        className={`${styles.stepItem ?? ""} ${selectedIdx === i ? (styles.stepActive ?? "") : ""}`}
                        onClick={() => { setSelectedIdx(i); }}
                      >
                        <span className={styles.stepNum}>{i + 1}</span>
                        <span className={styles.stepNodeId}>{step.record.node_id}</span>
                        <span className={`${styles.stepKind ?? ""} ${kindClass(step.record.kind)}`}>
                          {step.record.kind}
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            </div>

            <div className={styles.card}>
              <div className={styles.cardHeader}>Detail</div>
              {activeStep != null ? (
                <StepDetail step={activeStep} />
              ) : (
                <p
                  style={{
                    padding: "1.5rem",
                    textAlign: "center",
                    color: "#667085",
                    fontStyle: "italic",
                  }}
                >
                  {stream.steps.length === 0
                    ? "Steps will appear here as the pipeline executes."
                    : "Click a step to see its details."}
                </p>
              )}
            </div>
          </div>

          <div className={styles.reportArea}>
            <LiveReport study={stream.study} status={stream.status} />
          </div>
        </>
      )}
      </div>
      </div>
    </div>
  );
}
