import { useEffect, useState } from "react";

export type BackendType = "model" | "scripted" | "unknown";

export interface LiveModeState {
  available: boolean;
  checking: boolean;
  message: string;
  backendType: BackendType;
  modelId: string | null;
}

export function useLiveMode(): LiveModeState {
  const [state, setState] = useState<LiveModeState>({
    available: false,
    checking: true,
    message: "Checking live mode availability…",
    backendType: "unknown",
    modelId: null,
  });

  useEffect(() => {
    let current = true;
    async function check() {
      try {
        const response = await fetch("/api/v1/live/status");
        if (!response.ok) {
          if (current) {
            setState({
              available: false,
              checking: false,
              message: "Live mode not available (backend offline)",
              backendType: "unknown",
              modelId: null,
            });
          }
          return;
        }
        const data = (await response.json()) as {
          live_mode: boolean;
          backend_available: boolean;
          backend_type: BackendType;
          model_id: string | null;
          message: string;
        };
        if (current) {
          setState({
            available: data.backend_available,
            checking: false,
            message: data.message,
            backendType: data.backend_type,
            modelId: data.model_id,
          });
        }
      } catch {
        if (current) {
          setState({
            available: false,
            checking: false,
            message: "Live mode not available (cannot reach API)",
            backendType: "unknown",
            modelId: null,
          });
        }
      }
    }
    void check();
    return () => {
      current = false;
    };
  }, []);

  return state;
}
