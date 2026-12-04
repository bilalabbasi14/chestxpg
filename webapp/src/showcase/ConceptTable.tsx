import type { VocabConcept, VocabRegion } from "./types";

export interface ConceptTableProps {
  regions: VocabRegion[];
  concepts: VocabConcept[];
}

const ASSERTION_STATES = [
  "present_definite",
  "present_probable",
  "indeterminate",
  "absent",
] as const;

export function ConceptTable({ regions, concepts }: ConceptTableProps) {
  const conceptMap = new Map(concepts.map((c) => [c.id, c]));

  return (
    <div style={{ overflowX: "auto" }}>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
        <thead>
          <tr style={{ background: "#f9fafb", textAlign: "left" }}>
            <th style={{ padding: "0.5rem 0.75rem", borderBottom: "2px solid #e4e7ec" }}>Region</th>
            <th style={{ padding: "0.5rem 0.75rem", borderBottom: "2px solid #e4e7ec" }}>Concept</th>
            <th style={{ padding: "0.5rem 0.75rem", borderBottom: "2px solid #e4e7ec" }}>Display Name</th>
            <th style={{ padding: "0.5rem 0.75rem", borderBottom: "2px solid #e4e7ec" }}>Pertinent Neg.</th>
          </tr>
        </thead>
        <tbody>
          {regions.map((region) =>
            region.concepts.map((cid, i) => {
              const concept = conceptMap.get(cid);
              return (
                <tr key={`${region.id}-${cid}`} style={{ borderBottom: "1px solid #e4e7ec" }}>
                  {i === 0 && (
                    <td
                      rowSpan={region.concepts.length}
                      style={{
                        padding: "0.5rem 0.75rem",
                        fontWeight: 600,
                        verticalAlign: "top",
                        background: "#f9fafb",
                      }}
                    >
                      {region.display}
                      <br />
                      <span style={{ fontSize: "0.75rem", color: "#667085", fontWeight: 400 }}>
                        {region.scope.join(", ")}
                      </span>
                    </td>
                  )}
                  <td style={{ padding: "0.5rem 0.75rem", fontFamily: "ui-monospace, monospace", fontSize: "0.8rem" }}>
                    {cid}
                  </td>
                  <td style={{ padding: "0.5rem 0.75rem" }}>
                    {concept?.display ?? "—"}
                  </td>
                  <td style={{ padding: "0.5rem 0.75rem", textAlign: "center" }}>
                    {concept?.pertinent_negative ? "✓" : ""}
                  </td>
                </tr>
              );
            }),
          )}
        </tbody>
      </table>

      <h4 style={{ marginTop: "1.5rem", fontSize: "0.95rem" }}>Assertion States</h4>
      <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap" }}>
        {ASSERTION_STATES.map((state) => (
          <span
            key={state}
            style={{
              padding: "0.25rem 0.6rem",
              borderRadius: "0.25rem",
              border: "1px solid #e4e7ec",
              fontSize: "0.8rem",
              fontFamily: "ui-monospace, monospace",
            }}
          >
            {state}
          </span>
        ))}
      </div>
    </div>
  );
}
