import { useEffect, useState } from "react";

export interface LiveModeState {
  available: boolean;
  checking: boolean;
  message: string;
}

export function useLiveMode(): LiveModeState {
  const [state, setState] = useState<LiveModeState>({
    available: false,
    checking: true,
    message: "Checking live mode availability…",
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
            });
          }
          return;
        }
        const data = (await response.json()) as {
          live_mode: boolean;
          backend_available: boolean;
          message: string;
        };
        if (current) {
          setState({
            available: data.backend_available,
            checking: false,
            message: data.message,
          });
        }
      } catch {
        if (current) {
          setState({
            available: false,
            checking: false,
            message: "Live mode not available (cannot reach API)",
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
