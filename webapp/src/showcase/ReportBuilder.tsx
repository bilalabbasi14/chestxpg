import { finalCheckRows, reportVersions } from "../study/report";
import type { StudyRecord } from "../study/types";
import styles from "./reportBuilder.module.css";

export interface ReportBuilderProps {
  study: StudyRecord;
  visibleStepIndex: number;
  totalSteps: number;
}

// Keyed by the sentence kinds the report records (lower case).
const KIND_CLASS: Record<string, string | undefined> = {
  finding: styles.kindFinding,
  negative: styles.kindNegative,
  limitation: styles.kindLimitation,
};

export function ReportBuilder({ study, visibleStepIndex, totalSteps }: ReportBuilderProps) {
  const versions = reportVersions(study);
  const finalReport = versions.at(-1);
  const sentences = finalReport?.sentences ?? [];

  const progress = totalSteps > 0 ? visibleStepIndex / totalSteps : 0;
  const visibleCount = Math.floor(progress * sentences.length);
  const shownSentences = sentences.slice(0, visibleCount);

  const checks = progress >= 1 ? finalCheckRows(finalReport?.final_check) : [];

  return (
    <div className={styles.builder}>
      <div className={styles.builderHeader}>
        <h4 className={styles.builderTitle}>Generated Report</h4>
        <span className={styles.sentenceCount}>
          {shownSentences.length} / {sentences.length} sentences
        </span>
      </div>
      {shownSentences.length === 0 ? (
        <p className={styles.empty}>Report sentences will appear as the pipeline runs…</p>
      ) : (
        <ul className={styles.sentenceList}>
          {shownSentences.map((s, i) => (
            <li key={i} className={styles.sentenceItem}>
              <span className={`${styles.kindTag ?? ""} ${KIND_CLASS[s.kind] ?? ""}`}>{s.kind}</span>
              <span className={styles.sentenceText}>{s.text}</span>
            </li>
          ))}
        </ul>
      )}
      {checks.length > 0 && (
        <div className={styles.checks}>
          {checks.map((c) => (
            <span
              key={c.check}
              className={`${styles.checkBadge ?? ""} ${
                c.result === "pass"
                  ? (styles.checkPass ?? "")
                  : c.result === "fail"
                    ? (styles.checkFail ?? "")
                    : (styles.checkNa ?? "")
              }`}
            >
              {c.check}: {c.result}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
