import styles from "./methodology.module.css";

export interface ArmMetric {
  arm: string;
  label: string;
  green: number;
  radgraph: number;
  chexbert: number;
}

export interface ArmComparisonProps {
  metrics: ArmMetric[];
}

function Bar({ value, max, color }: { value: number; max: number; color: string }) {
  const pct = max > 0 ? (value / max) * 100 : 0;
  return (
    <div className={styles.barTrack}>
      <div
        className={styles.barFill}
        style={{ width: `${String(pct)}%`, background: color }}
      />
      <span className={styles.barValue}>{value.toFixed(2)}</span>
    </div>
  );
}

const METRIC_COLS = [
  { key: "green" as const, label: "GREEN", color: "#16a34a" },
  { key: "radgraph" as const, label: "RadGraph F1", color: "#2563eb" },
  { key: "chexbert" as const, label: "CheXbert F1", color: "#7c3aed" },
] as const;

export function ArmComparison({ metrics }: ArmComparisonProps) {
  const maxVal = Math.max(
    ...metrics.flatMap((m) => [m.green, m.radgraph, m.chexbert]),
    1,
  );

  return (
    <div className={styles.armCompare}>
      {METRIC_COLS.map((col) => (
        <div key={col.key} className={styles.metricGroup}>
          <h4 className={styles.metricLabel}>{col.label}</h4>
          {metrics.map((m) => (
            <div key={m.arm} className={styles.metricRow}>
              <span className={styles.armLabel}>{m.label}</span>
              <Bar value={m[col.key]} max={maxVal} color={col.color} />
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
