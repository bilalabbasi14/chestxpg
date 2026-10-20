import { backendBadge, statusBadge, type BadgeSpec } from "./badges";
import styles from "./Badge.module.css";

// No prop hides a badge (W3): whether one shows is decided only by badges.ts.
export function Badge({ spec }: { spec: BadgeSpec }) {
  return (
    <span className={`${styles.badge ?? ""} ${styles[spec.tone] ?? ""}`} title={spec.title}>
      {spec.label}
    </span>
  );
}

export function BackendBadge({
  kind,
  simulated = false,
}: {
  kind: string | null | undefined;
  simulated?: boolean;
}) {
  const spec = backendBadge(kind, simulated);
  return spec === null ? null : <Badge spec={spec} />;
}

export function StatusBadge({ status }: { status: string | null | undefined }) {
  const spec = statusBadge(status);
  return spec === null ? null : <Badge spec={spec} />;
}
