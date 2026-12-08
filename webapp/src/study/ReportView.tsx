import { useState } from "react";

import rv from "../ui/reviewer.module.css";
import { entryRow } from "./playback";
import { citedEntries, finalCheckRows, removedSentences, reportVersions } from "./report";
import local from "./study.module.css";
import type { ReportSentence, StudyRecord } from "./types";

export interface ReportViewProps {
  study: StudyRecord;
  selected: ReportSentence | null;
  onSelect: (sentence: ReportSentence | null) => void;
}

function kindTagClass(kind: string): string {
  if (kind === "finding") return local.tagFinding ?? "";
  if (kind === "negative") return local.tagNegative ?? "";
  if (kind === "limitation") return local.tagLimitation ?? "";
  return "";
}

/** The report (design §3.5): sentences tagged finding / negative / limitation; picking one
 * marks the evidence it cites (and, on the graph, the nodes that recorded it); report
 * versions, final-check results and removed sentences. */
export function ReportView({ study, selected, onSelect }: ReportViewProps) {
  const versions = reportVersions(study);
  const [versionIndex, setVersionIndex] = useState(versions.length - 1);
  const report = versions[Math.min(versionIndex, versions.length - 1)];
  const evidence = study.final_state.evidence ?? [];
  const cited = selected === null ? null : citedEntries(selected, evidence);
  const citedIds = new Set(cited?.entries.map((e) => e.entry_id) ?? []);
  const removed = removedSentences(study);

  return (
    <section className={rv.section} aria-label="Report">
      <h2 className={rv.sectionTitle}>Report</h2>
      {report === undefined ? (
        <p className={rv.note}>No report was written for this study.</p>
      ) : (
        <>
          <div className={rv.card}>
            <div className={rv.cardHeader}>
              <h3 className={rv.cardTitle}>Sentences</h3>
              <label className={local.versionLabel}>
                Version{" "}
                <select
                  aria-label="Report version"
                  value={versionIndex}
                  onChange={(e) => {
                    setVersionIndex(Number(e.target.value));
                    onSelect(null);
                  }}
                  className={local.versionSelect}
                >
                  {versions.map((v, i) => (
                    <option key={v.version} value={i}>
                      {v.version}
                      {i === versions.length - 1 ? " (final)" : ""}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className={rv.cardBody}>
              <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
                {(report.sentences ?? []).map((sentence, i) => (
                  <li key={i} className={local.sentenceRow}>
                    <span className={`${local.tag ?? ""} ${kindTagClass(sentence.kind)}`}>
                      {sentence.kind}
                    </span>
                    <button
                      type="button"
                      className={`${local.sentence ?? ""} ${sentence === selected ? (local.sentenceSelected ?? "") : ""}`}
                      aria-pressed={sentence === selected}
                      onClick={() => { onSelect(sentence === selected ? null : sentence); }}
                    >
                      {sentence.text}
                    </button>
                    {sentence.region != null && (
                      <span className={`${rv.pill ?? ""} ${rv.pillNeutral ?? ""} ${local.regionPill ?? ""}`}>
                        {sentence.region}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div className={`${rv.card ?? ""} ${local.reportCard ?? ""}`}>
            <div className={rv.cardHeader}>
              <h3 className={rv.cardTitle}>Final check (version {report.version})</h3>
            </div>
            <table className={rv.table}>
              <tbody>
                {finalCheckRows(report.final_check).map((row) => (
                  <tr key={row.check}>
                    <td style={{ fontWeight: 600 }}>{row.check}</td>
                    <td>
                      <span
                        className={`${rv.pill ?? ""} ${
                          row.result === "pass"
                            ? (rv.pillSuccess ?? "")
                            : row.result === "fail"
                              ? (rv.pillError ?? "")
                              : (rv.pillNeutral ?? "")
                        }`}
                      >
                        {row.result}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {removed.length > 0 && (
        <div className={`${rv.card ?? ""} ${local.reportCard ?? ""}`}>
          <div className={rv.cardHeader}>
            <h3 className={rv.cardTitle}>Removed sentences</h3>
            <span className={`${rv.pill ?? ""} ${rv.pillWarning ?? ""}`}>{removed.length}</span>
          </div>
          <div className={rv.cardBody}>
            <ul className={local.removedList}>
              {removed.map((r) => (
                <li key={r.text}>
                  &ldquo;{r.text}&rdquo;: <span className={rv.note}>{r.reason}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      <div className={`${rv.card ?? ""} ${local.reportCard ?? ""}`}>
        <div className={rv.cardHeader}>
          <h3 className={rv.cardTitle}>
            Evidence{cited === null ? "" : " (cited by selected sentence)"}
          </h3>
        </div>
        {cited !== null && cited.missing.length > 0 && (
          <div className={local.evidenceNote}>
            <p className={rv.problems}>
              Cited but not in the evidence: {cited.missing.join(", ")}
            </p>
          </div>
        )}
        {cited?.region != null && (
          <div className={local.evidenceNote}>
            <p className={rv.note}>Limitation for region {cited.region}.</p>
          </div>
        )}
        <table className={rv.table}>
          <thead>
            <tr>
              <th>concept</th>
              <th>assertion</th>
              <th>side</th>
              <th>zone</th>
              <th>region</th>
              <th>source node</th>
              <th>support</th>
            </tr>
          </thead>
          <tbody>
            {evidence.map((entry) => {
              const row = entryRow(entry);
              const isCited = citedIds.has(entry.entry_id);
              return (
                <tr
                  key={entry.entry_id}
                  data-entry-id={entry.entry_id}
                  data-cited={isCited ? "true" : "false"}
                  className={isCited ? local.cited : ""}
                  title={entry.entry_id}
                >
                  <td>{row.concept}</td>
                  <td>{row.assertion}</td>
                  <td>{row.side}</td>
                  <td>{row.zone}</td>
                  <td>{row.region}</td>
                  <td>{row.source_node}</td>
                  <td>{row.support}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
