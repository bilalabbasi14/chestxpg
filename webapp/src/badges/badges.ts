// Badge logic for honest labelling (decision 0013, W3). A badge is shown for anything
// that is not a real result: scripted runs are SIMULATED, draft graphs are DRAFT, and a
// missing or unknown value is shown as such. Only `model` backends and `frozen` graphs
// get no badge; nothing else can hide one.

export type BadgeTone = "simulated" | "draft" | "warning";

export interface BadgeSpec {
  label: string;
  tone: BadgeTone;
  title: string;
}

export function backendBadge(
  kind: string | null | undefined,
  simulated = false,
): BadgeSpec | null {
  if (kind === "scripted" || simulated) {
    return {
      label: "SIMULATED",
      tone: "simulated",
      title: "Scripted backends: no real images or models. These logs are not results.",
    };
  }
  if (kind === "model") {
    return null;
  }
  if (kind === null || kind === undefined) {
    return {
      label: "backend: not recorded",
      tone: "warning",
      title: "The run manifest does not say which backends produced it.",
    };
  }
  return {
    label: `backend: unknown (${kind})`,
    tone: "warning",
    title: "The run manifest names a backend kind this app does not know.",
  };
}

export function statusBadge(status: string | null | undefined): BadgeSpec | null {
  if (status === "draft") {
    return {
      label: "DRAFT",
      tone: "draft",
      title: "Draft graph: not frozen, may still change.",
    };
  }
  if (status === "frozen") {
    return null;
  }
  if (status === null || status === undefined) {
    return {
      label: "status: not recorded",
      tone: "warning",
      title: "The registry gives no status for this graph.",
    };
  }
  return {
    label: `status: unknown (${status})`,
    tone: "warning",
    title: "The registry names a graph status this app does not know.",
  };
}
