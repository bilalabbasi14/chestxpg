import { useCallback, useRef, useState } from "react";

import type { CallRecord, DecisionRecord, StepRecord, StudyRecord } from "../study/types";
import { runRequestBody } from "./liveImages";

export type LiveStatus = "idle" | "starting" | "running" | "completed" | "error" | "cancelled";

export interface LiveStep {
  record: StepRecord;
  calls: CallRecord[];
  decisions: DecisionRecord[];
}

export interface LiveStreamState {
  status: LiveStatus;
  runId: string | null;
  steps: LiveStep[];
  message: string;
  /** The finished study record (with its report), sent once at the end of the run. */
  study: StudyRecord | null;
}

export interface LiveStreamActions {
  /** Start a run: a scripted scenario, or with a real model the image it reads (null: the
   * server's first image). */
  start: (scenario: string, imageRef?: string | null) => void;
  cancel: () => void;
  reset: () => void;
}

const INITIAL: LiveStreamState = {
  status: "idle",
  runId: null,
  steps: [],
  message: "",
  study: null,
};

export function useLiveStream(): [LiveStreamState, LiveStreamActions] {
  const [state, setState] = useState<LiveStreamState>(INITIAL);
  const eventSourceRef = useRef<EventSource | null>(null);
  const pendingCalls = useRef<CallRecord[]>([]);
  const pendingDecisions = useRef<DecisionRecord[]>([]);

  const cleanup = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
  }, []);

  const start = useCallback(
    (scenario: string, imageRef: string | null = null) => {
      cleanup();
      pendingCalls.current = [];
      pendingDecisions.current = [];
      setState({ ...INITIAL, status: "starting", message: "Starting pipeline..." });

      fetch("/api/v1/live/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: runRequestBody(scenario, imageRef),
      })
        .then(async (res) => {
          if (!res.ok) {
            const text = await res.text();
            setState((s) => ({ ...s, status: "error", message: `Failed to start: ${text}` }));
            return;
          }
          const data = (await res.json()) as { run_id: string };
          const runId = data.run_id;
          setState((s) => ({ ...s, status: "running", runId, message: "Executing pipeline..." }));

          const es = new EventSource(`/api/v1/live/run/${runId}/events`);
          eventSourceRef.current = es;

          es.addEventListener("call", (e: MessageEvent<string>) => {
            const call = JSON.parse(e.data) as CallRecord;
            pendingCalls.current.push(call);
          });

          es.addEventListener("decision", (e: MessageEvent<string>) => {
            const dec = JSON.parse(e.data) as DecisionRecord;
            pendingDecisions.current.push(dec);
          });

          es.addEventListener("step", (e: MessageEvent<string>) => {
            const record = JSON.parse(e.data) as StepRecord;
            const calls = [...pendingCalls.current];
            const decisions = [...pendingDecisions.current];
            pendingCalls.current = [];
            pendingDecisions.current = [];
            const step: LiveStep = { record, calls, decisions };
            setState((prev) => ({
              ...prev,
              steps: [...prev.steps, step],
              message: `Step: ${record.node_id ?? "?"} (${record.kind})`,
            }));
          });

          es.addEventListener("study", (e: MessageEvent<string>) => {
            const study = JSON.parse(e.data) as StudyRecord;
            setState((prev) => ({ ...prev, study }));
          });

          es.addEventListener("done", (e: MessageEvent<string>) => {
            const data = JSON.parse(e.data) as { message: string };
            setState((prev) => ({ ...prev, status: "completed", message: data.message }));
            cleanup();
          });

          es.addEventListener("error", (e: Event) => {
            const me = e as MessageEvent<string>;
            if (me.data) {
              const data = JSON.parse(me.data) as { message: string };
              setState((prev) => ({ ...prev, status: "error", message: data.message }));
            } else {
              setState((prev) => ({ ...prev, status: "error", message: "Connection lost" }));
            }
            cleanup();
          });

          es.onerror = () => {
            setState((prev) => {
              if (prev.status === "completed" || prev.status === "error") return prev;
              return { ...prev, status: "error", message: "SSE connection lost" };
            });
            cleanup();
          };
        })
        .catch((err: unknown) => {
          const msg = err instanceof Error ? err.message : "Unknown error";
          setState((s) => ({ ...s, status: "error", message: msg }));
        });
    },
    [cleanup],
  );

  const cancel = useCallback(() => {
    cleanup();
    if (state.runId) {
      void fetch(`/api/v1/live/run/${state.runId}`, { method: "DELETE" });
    }
    setState((prev) => ({ ...prev, status: "cancelled", message: "Cancelled by user" }));
  }, [cleanup, state.runId]);

  const reset = useCallback(() => {
    cleanup();
    pendingCalls.current = [];
    pendingDecisions.current = [];
    setState(INITIAL);
  }, [cleanup]);

  return [state, { start, cancel, reset }];
}
