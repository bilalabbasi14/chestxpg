import rv from "../ui/reviewer.module.css";
import { measureSections, type MeasureBlock, type SectionId } from "./measures";
import local from "./run.module.css";
import type { MeasureSummary } from "./types";

const SECTION_ICONS: Record<SectionId, { icon: string; cls: string }> = {
  coverage: { icon: "☆", cls: local.sectionIconCoverage ?? "" },
  failures: { icon: "⚠", cls: local.sectionIconFailures ?? "" },
  conflicts: { icon: "↔", cls: local.sectionIconConflicts ?? "" },
  guidance: { icon: "✧", cls: local.sectionIconGuidance ?? "" },
  cost: { icon: "⧗", cls: local.sectionIconCost ?? "" },
};

function BlockView({ block }: { block: MeasureBlock }) {
  const tone = block.tone === null ? "" : (local[block.tone] ?? "");
  return (
    <div className={tone}>
      {block.title !== null && <h5 className={local.blockTitle}>{block.title}</h5>}
      {block.rows.length === 0 ? (
        <p className={rv.note}>{block.empty ?? "None."}</p>
      ) : (
        <table className={rv.table}>
          <tbody>
            {block.rows.map((r) => (
              <tr key={`${r.field}:${r.item ?? ""}:${String(r.ref)}`} className={r.ref ? local.ref : ""}>
                <td className={local.measure}>{r.label}</td>
                <td>{r.text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

/** The run's process measures (design §3.6; decision 0011), one block per summary group. */
export function SummaryDashboard({ summary }: { summary: MeasureSummary }) {
  return (
    <div className={rv.section}>
      <h2 className={rv.sectionTitle}>Summary</h2>
      <p className={rv.note}>
        Every rate is shown as value (numerator / denominator); a zero denominator is n/a.
        {!summary.vocabulary_checked &&
          " Unanswered pertinent negatives are not computed: the run's vocabulary is not this app's."}
      </p>
      {summary.groups.length === 0 && <p className={rv.empty}>No studies.</p>}
      {summary.groups.map((g) => (
        <div key={`${g.key.run_id}/${g.key.arm}/${g.key.graph_id}`} className={rv.card}>
          <div className={rv.cardHeader}>
            <h3 className={rv.cardTitle}>
              {g.key.run_id} / {g.key.arm} / {g.key.graph_id}
            </h3>
            <span className={`${rv.pill ?? ""} ${rv.pillNeutral ?? ""}`}>
              {g.n_studies} {g.n_studies === 1 ? "study" : "studies"}
            </span>
          </div>
          <div className={rv.cardBody}>
            <div className={local.sections}>
              {measureSections(g).map((s) => {
                const info = SECTION_ICONS[s.id];
                return (
                  <section key={s.id} className={local.section}>
                    <h4 className={rv.sectionSub}>
                      <span className={`${local.sectionIcon ?? ""} ${info.cls}`}>{info.icon}</span>
                      {s.title}
                    </h4>
                    {s.blocks.map((b) => (
                      <BlockView key={b.title ?? s.id} block={b} />
                    ))}
                  </section>
                );
              })}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
