import { useState } from "react";

import styles from "../ui/ui.module.css";
import { entryRow } from "./playback";
import { citedEntries, finalCheckRows, removedSentences, reportVersions } from "./report";
import local from "./study.module.css";
import type { ReportSentence, StudyRecord } from "./types";

export interface ReportViewProps {
  study: StudyRecord;
  selected: ReportSentence | null;
  onSelect: (sentence: ReportSentence | null) => void;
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
    <section aria-label="Report">
      <h3>Report</h3>
      {report === undefined ? (
        <p>No report was written for this study.</p>
      ) : (
        <>
          <label>
            Report version{" "}
            <select
              aria-label="Report version"
              value={versionIndex}
              onChange={(e) => {
                setVersionIndex(Number(e.target.value));
                onSelect(null);
              }}
            >
              {versions.map((v, i) => (
                <option key={v.version} value={i}>
                  {v.version}
                  {i === versions.length - 1 ? " (final)" : ""}
                </option>
              ))}
            </select>
          </label>
          <ul>
            {(report.sentences ?? []).map((sentence, i) => (
              <li key={i}>
                <span className={local.tag}>{sentence.kind}</span>
                <button
                  type="button"
                  className={`${local.sentence ?? ""} ${sentence === selected ? (local.sentenceSelected ?? "") : ""}`}
                  aria-pressed={sentence === selected}
                  onClick={() => { onSelect(sentence === selected ? null : sentence); }}
                >
                  {sentence.text}
                </button>
                {sentence.region != null && <span> (region: {sentence.region})</span>}
              </li>
            ))}
          </ul>

          <h4>Final check (version {report.version})</h4>
          <table className={styles.table}>
            <tbody>
              {finalCheckRows(report.final_check).map((row) => (
                <tr key={row.check}>
                  <td>{row.check}</td>
                  <td>{row.result}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h4>Removed sentences</h4>
      {removed.length === 0 ? (
        <p>None.</p>
      ) : (
        <ul>
          {removed.map((r) => (
            <li key={r.text}>
              “{r.text}”: {r.reason}
            </li>
          ))}
        </ul>
      )}

      <h4>Evidence{cited === null ? "" : " cited by the selected sentence (marked)"}</h4>
      {cited !== null && cited.missing.length > 0 && (
        <p className={styles.problems}>
          Cited but not in the evidence: {cited.missing.join(", ")}
        </p>
      )}
      {cited?.region != null && <p>Limitation for region {cited.region}.</p>}
      <table className={styles.table}>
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
    </section>
  );
}
