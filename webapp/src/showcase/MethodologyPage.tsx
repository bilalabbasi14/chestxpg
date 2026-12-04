import { nodeStyle } from "../graph/styles";
import type { NodeKind } from "../graph/roles";
import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import { ConceptTable } from "./ConceptTable";
import { useDemoData } from "./demoData";
import styles from "./methodology.module.css";

const NODE_TYPES: { kind: NodeKind; name: string; desc: string }[] = [
  { kind: "startend", name: "START / END", desc: "Entry and exit points of the graph" },
  { kind: "mandatory", name: "Mandatory", desc: "Always executed: ASSESS_REGION, RECORD, VERIFY, GENERATE_REPORT, FINAL_CHECK, QUALITY" },
  { kind: "decide", name: "DECIDE", desc: "Adaptive decision nodes: guidance LLM + controller choose the next action" },
  { kind: "optional", name: "Optional", desc: "Triggered by DECIDE: ZOOM, SECOND_READ, PROBE" },
];

const EVIDENCE_EXAMPLE = `{
  "entry_id": "e-001",
  "concept": "PLEURAL_EFFUSION",
  "assertion": "present_probable",
  "side": "left",
  "zone": "lower",
  "region": "pleura",
  "source_node": "ASSESS_REGION_pleura",
  "support": [
    {
      "source": "ASSESS_REGION_lung_left",
      "assertion": "indeterminate",
      "side": "left",
      "agrees": true
    }
  ]
}`;

const LEXICON_EVIDENCE = `concept: PLEURAL_EFFUSION
assertion: present_probable
side: left
zone: lower
region: pleura`;

const LEXICON_SENTENCE = `FINDING: There is probable left-sided
pleural effusion, with blunting of the
left costophrenic angle.`;

export function MethodologyPage() {
  const { vocabSummary } = useDemoData();
  const vocab = useAsync(() => vocabSummary(), [vocabSummary]);

  return (
    <div className={styles.page}>
      <h2 className={styles.pageTitle}>Methodology</h2>
      <p className={styles.pageSubtitle}>
        ChestXPG uses a procedural graph to guide a vision-language model through structured,
        region-by-region chest X-ray analysis. This page explains the core concepts, the graph
        structure, and how traceable radiology reports are generated from structured evidence.
      </p>

      {/* Procedural Graph Concept */}
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>The Procedural Graph</h3>
        <p className={styles.text}>
          Instead of asking a VLM to generate a free-text report in one pass, ChestXPG defines
          a directed graph of processing steps. Each node in the graph performs a specific task:
          assessing a single anatomical region, making an adaptive decision, zooming into a
          hemithorax crop, verifying consistency, or generating the final report. The graph
          ensures every region is covered, every finding is recorded as structured evidence, and
          every sentence in the final report traces back to its source.
        </p>
        <p className={styles.text}>
          The graph has three types of edges: <strong>NEXT</strong> (the main backbone),{" "}
          <strong>TRIGGERS</strong> (side trips from DECIDE nodes to optional checks), and{" "}
          <strong>OPTION</strong> (conditional branches). A DECIDE node consults a guidance LLM
          for advice, then a deterministic controller picks the action from the admissible set.
        </p>
      </section>

      {/* Node Type Legend */}
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Node Types</h3>
        <div className={styles.legendGrid}>
          {NODE_TYPES.map((nt) => {
            const style = nodeStyle(nt.kind);
            return (
              <div key={nt.kind} className={styles.legendItem}>
                <div
                  className={styles.legendSwatch}
                  style={{
                    background: style.background,
                    borderColor: style.borderColor,
                    borderStyle: style.borderStyle,
                  }}
                />
                <div className={styles.legendText}>
                  <div className={styles.legendName}>{nt.name}</div>
                  <div className={styles.legendDesc}>{nt.desc}</div>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Concept Hierarchy */}
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Concepts and Regions</h3>
        <p className={styles.text}>
          The vocabulary defines which radiological concepts each region is responsible for.
          Active concepts have pertinent negative status: the report explicitly notes their
          absence when no evidence supports them. Each concept has an owner region that is
          the primary assessor, though findings from other regions provide supporting evidence.
        </p>
        <AsyncView state={vocab}>
          {(v) => <ConceptTable regions={v.regions} concepts={v.concepts} />}
        </AsyncView>
      </section>

      {/* Evidence Structure */}
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Evidence Structure</h3>
        <p className={styles.text}>
          Every finding from a VLM call is recorded as a structured <strong>EvidenceEntry</strong>.
          Each entry captures the concept, its assertion strength, anatomical location
          (side, zone, region), which graph node produced it, and supporting or conflicting
          evidence from other nodes. This structure is what makes the final report fully
          traceable.
        </p>
        <pre className={styles.evidenceBox}>{EVIDENCE_EXAMPLE}</pre>
      </section>

      {/* Lexicon Rendering */}
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>From Evidence to Report</h3>
        <p className={styles.text}>
          Reports are not generated by the VLM as free text. Instead, the GENERATE_REPORT
          node renders sentences from the evidence records using a deterministic lexicon.
          Each sentence maps to specific evidence entries, and each entry traces to a VLM call.
          The final check then validates coverage, traceability, contradiction, laterality,
          and negative provenance.
        </p>
        <div className={styles.lexiconSplit}>
          <div className={styles.lexiconBox}>
            <div className={styles.lexiconTitle}>Evidence Record</div>
            <pre style={{ margin: 0, fontSize: "0.82rem", lineHeight: 1.6 }}>{LEXICON_EVIDENCE}</pre>
          </div>
          <div className={styles.lexiconBox}>
            <div className={styles.lexiconTitle}>Rendered Sentence</div>
            <pre style={{ margin: 0, fontSize: "0.82rem", lineHeight: 1.6 }}>{LEXICON_SENTENCE}</pre>
          </div>
        </div>
      </section>

      {/* Three Arms Compared */}
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Experimental Arms</h3>
        <p className={styles.text}>
          The project compares three approaches to chest X-ray report generation, all using
          the same VLM (MedGemma-4B). The arms differ in how much structure guides the process.
        </p>
        <div className={styles.armsVisual}>
          <div className={styles.armBox}>
            <h4 className={styles.armBoxTitle}>Arm A: Single Pass</h4>
            <p className={styles.armBoxSub}>One VLM call, no structure</p>
            <ul className={styles.armBoxList}>
              <li>Full CXR image in, free-text report out</li>
              <li>No region-by-region assessment</li>
              <li>No structured evidence</li>
              <li>No verification or consistency checks</li>
              <li>Baseline for comparison</li>
            </ul>
          </div>
          <div className={styles.armBox}>
            <h4 className={styles.armBoxTitle}>Arm B: Agent Loop</h4>
            <p className={styles.armBoxSub}>Iterative refinement, no graph</p>
            <ul className={styles.armBoxList}>
              <li>Initial draft from full CXR</li>
              <li>Guidance LLM suggests zoom or second read</li>
              <li>Controller decides whether to refine</li>
              <li>No predefined region order</li>
              <li>No structured evidence model</li>
            </ul>
          </div>
          <div className={`${styles.armBox ?? ""} ${styles.armBoxHighlight ?? ""}`}>
            <h4 className={styles.armBoxTitle}>Arm D: Procedural Graph</h4>
            <p className={styles.armBoxSub}>Structured, region-by-region, fully traceable</p>
            <ul className={styles.armBoxList}>
              <li>Graph defines region order and decision points</li>
              <li>Each region assessed with structured output</li>
              <li>Evidence entries with concept, assertion, location</li>
              <li>Bilateral merge and conflict resolution</li>
              <li>Deterministic report from evidence via lexicon</li>
              <li>5 final checks (coverage, traceability, etc.)</li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  );
}
