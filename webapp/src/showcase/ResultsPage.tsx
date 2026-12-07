import styles from "./results.module.css";

interface Evaluator {
  name: string;
  counts: string;
  better: "Lower" | "Higher";
  role: string;
}

/** Outcomes as fixed by the pre-registration (A-0 v1.0 §6). */
const EVALUATORS: readonly Evaluator[] = [
  {
    name: "GREEN clinically significant errors per study",
    counts:
      "False findings, missed findings, location or laterality errors and severity errors " +
      "(GREEN categories (a)–(d)), as a count",
    better: "Lower",
    role: "Primary outcome",
  },
  {
    name: "CheXbert asserted disagreements per study",
    counts:
      "Pathology labels, of 12, on which the generated and reference reports disagree " +
      "(positive or uncertain counts as asserted)",
    better: "Lower",
    role: "Secondary, robustness check",
  },
  {
    name: "RadGraph F1",
    counts: "Mean of entity F1 and relation F1 between the generated and reference reports",
    better: "Higher",
    role: "Secondary, robustness check",
  },
];

export function ResultsPage() {
  return (
    <div className={styles.page}>
      <h2 className={styles.pageTitle}>Results</h2>
      <p className={styles.pageSubtitle}>
        How the three arms are compared, as fixed in the pre-registration before any test run.
        The results themselves are reported in the research paper, not on this page.
      </p>

      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Primary comparison</h3>
        <p className={styles.text}>
          Arm D (procedural graph) is compared with arm B (multi-step agent without a graph) on
          the official MIMIC-CXR test split. The statistic is the mean paired difference D − B in
          GREEN clinically significant errors per study, with a 95% bootstrap confidence
          interval. The hypothesis is that D makes fewer errors: D − B below 0, with the interval
          excluding 0.
        </p>
        <p className={styles.text}>
          Arm A (single pass) is a descriptive reference, with no hypothesis attached.
        </p>
      </section>

      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Evaluators</h3>
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th>Measure</th>
                <th>What it counts</th>
                <th>Better when</th>
                <th>Role</th>
              </tr>
            </thead>
            <tbody>
              {EVALUATORS.map((e) => (
                <tr key={e.name}>
                  <td>{e.name}</td>
                  <td>{e.counts}</td>
                  <td>{e.better}</td>
                  <td>{e.role}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className={styles.text}>
          A significant primary result counts as robust only if CheXbert and RadGraph F1 point the
          same way as GREEN; otherwise it is evaluator-dependent.
        </p>
      </section>

      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Process measures</h3>
        <p className={styles.text}>
          Also recorded for every arm, as exploratory measures: model calls, input and output
          tokens, and wall-clock time per study, and report length in words.
        </p>
      </section>
    </div>
  );
}
