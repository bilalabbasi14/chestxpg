import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import { ArmComparison, type ArmMetric } from "./ArmComparison";
import styles from "./results.module.css";

interface ProcessMeasures {
  calls_per_study: number;
  tokens_in_per_study: number;
  tokens_out_per_study: number;
  coverage_rate: number;
  avg_latency_s: number;
}

interface ResultsData {
  description: string;
  arms: ArmMetric[];
  process_measures: Record<string, ProcessMeasures>;
}

async function loadResults(): Promise<ResultsData> {
  const response = await fetch("/demo/results.json");
  if (!response.ok) throw new Error(`Failed to load results: ${String(response.status)}`);
  return (await response.json()) as ResultsData;
}

const PROCESS_COLS: { key: keyof ProcessMeasures; label: string; fmt: (v: number) => string }[] = [
  { key: "calls_per_study", label: "VLM Calls / Study", fmt: (v) => v.toFixed(1) },
  { key: "tokens_in_per_study", label: "Tokens In / Study", fmt: (v) => v.toLocaleString() },
  { key: "tokens_out_per_study", label: "Tokens Out / Study", fmt: (v) => v.toLocaleString() },
  { key: "coverage_rate", label: "Region Coverage", fmt: (v) => `${(v * 100).toFixed(0)}%` },
  { key: "avg_latency_s", label: "Avg. Latency (s)", fmt: (v) => v.toFixed(1) },
];

function ProcessTable({ measures }: { measures: Record<string, ProcessMeasures> }) {
  const arms = ["A", "B", "D"] as const;
  return (
    <div style={{ overflowX: "auto" }}>
      <table className={styles.processTable}>
        <thead>
          <tr>
            <th>Metric</th>
            {arms.map((a) => (
              <th key={a}>Arm {a}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {PROCESS_COLS.map((col) => (
            <tr key={col.key}>
              <td style={{ fontWeight: 600 }}>{col.label}</td>
              {arms.map((a) => {
                const m = measures[a];
                return (
                  <td key={a} className={a === "D" ? styles.armHighlight : undefined}>
                    {m != null ? col.fmt(m[col.key]) : "—"}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ResultsPage() {
  const data = useAsync(loadResults, []);

  return (
    <div className={styles.page}>
      <h2 className={styles.pageTitle}>Results</h2>
      <p className={styles.pageSubtitle}>
        Comparison of the three experimental arms across report quality metrics and process
        measures. Arm D (procedural graph) achieves the highest scores while maintaining full
        region coverage.
      </p>
      <div className={styles.disclaimer}>
        These are illustrative placeholder values for the showcase interface. Actual experimental
        results will be published with the research paper.
      </div>

      <AsyncView state={data}>
        {(d) => (
          <>
            {/* Key Metrics */}
            <section className={styles.section}>
              <h3 className={styles.sectionTitle}>Key Metrics (Arm D)</h3>
              <div className={styles.metricsGrid}>
                {d.arms
                  .filter((a) => a.arm === "D")
                  .map((m) => (
                    <div key="green" style={{ display: "contents" }}>
                      <div className={styles.metricCard}>
                        <p className={styles.metricValue}>{m.green.toFixed(2)}</p>
                        <p className={styles.metricName}>GREEN Score</p>
                        <p className={styles.metricDesc}>Composite report quality</p>
                      </div>
                      <div className={styles.metricCard}>
                        <p className={styles.metricValue}>{m.radgraph.toFixed(2)}</p>
                        <p className={styles.metricName}>RadGraph F1</p>
                        <p className={styles.metricDesc}>Entity and relation extraction</p>
                      </div>
                      <div className={styles.metricCard}>
                        <p className={styles.metricValue}>{m.chexbert.toFixed(2)}</p>
                        <p className={styles.metricName}>CheXbert F1</p>
                        <p className={styles.metricDesc}>Clinical label accuracy</p>
                      </div>
                      <div className={styles.metricCard}>
                        <p className={styles.metricValue}>100%</p>
                        <p className={styles.metricName}>Coverage</p>
                        <p className={styles.metricDesc}>All 7 regions assessed</p>
                      </div>
                    </div>
                  ))}
              </div>
            </section>

            {/* Arm Comparison Chart */}
            <section className={styles.section}>
              <h3 className={styles.sectionTitle}>Arm Comparison</h3>
              <ArmComparison metrics={d.arms} />
            </section>

            {/* Process Measures */}
            <section className={styles.section}>
              <h3 className={styles.sectionTitle}>Process Measures</h3>
              <ProcessTable measures={d.process_measures} />
            </section>
          </>
        )}
      </AsyncView>
    </div>
  );
}
