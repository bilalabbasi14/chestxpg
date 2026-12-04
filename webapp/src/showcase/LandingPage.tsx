import { Link } from "react-router";

import styles from "./landing.module.css";

const PIPELINE_STEPS = [
  { label: "Image", sub: "Chest X-ray", cls: styles.stepStart, icon: "CXR" },
  { label: "Quality", sub: "Check", cls: styles.stepQuality, icon: "Q" },
  { label: "Region 1", sub: "Airway", cls: styles.stepRegion, icon: "R1" },
  { label: "Region 2", sub: "Right lung", cls: styles.stepRegion, icon: "R2" },
  { label: "Region 3", sub: "Left lung", cls: styles.stepRegion, icon: "R3" },
  { label: "Region 4", sub: "Pleura", cls: styles.stepRegion, icon: "R4" },
  { label: "Region 5", sub: "Heart", cls: styles.stepRegion, icon: "R5" },
  { label: "Region 6", sub: "Bones", cls: styles.stepRegion, icon: "R6" },
  { label: "Region 7", sub: "Devices", cls: styles.stepRegion, icon: "R7" },
  { label: "Merge", sub: "Bilateral", cls: styles.stepVerify, icon: "M" },
  { label: "Verify", sub: "Conflicts", cls: styles.stepVerify, icon: "V" },
  { label: "Report", sub: "Generate", cls: styles.stepReport, icon: "W" },
  { label: "Final", sub: "Check", cls: styles.stepCheck, icon: "FC" },
] as const;

const STATS = [
  { number: "7", label: "Anatomical regions" },
  { number: "11", label: "Active concepts" },
  { number: "5", label: "Final checks" },
  { number: "3", label: "Experimental arms" },
] as const;

export function LandingPage() {
  return (
    <div className={styles.page}>
      {/* Hero */}
      <section className={styles.hero}>
        <h2 className={styles.heroTitle}>ChestXPG</h2>
        <p className={styles.heroTagline}>
          Structured region-by-region chest X-ray report generation guided by a procedural
          graph. A research project exploring whether graph-guided procedures improve the
          reliability and traceability of VLM-generated radiology reports.
        </p>
        <div className={styles.heroCtas}>
          <Link to="/demo" className={styles.ctaPrimary}>
            Explore Demo Cases
          </Link>
          <Link to="/methodology" className={styles.ctaSecondary}>
            View Methodology
          </Link>
          <span className={`${styles.ctaSecondary ?? ""} ${styles.ctaDisabled ?? ""}`} title="Live demo available at scheduled events">
            Try Live Demo
          </span>
        </div>
      </section>

      {/* Pipeline overview */}
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>How It Works</h3>
        <div className={styles.pipeline}>
          {PIPELINE_STEPS.map((step, i) => (
            <span key={step.label + step.sub} style={{ display: "contents" }}>
              {i > 0 && <span className={styles.pipelineArrow}>{"→"}</span>}
              <div className={styles.pipelineStep}>
                <div className={`${styles.stepIcon ?? ""} ${step.cls ?? ""}`}>{step.icon}</div>
                <span className={styles.stepLabel}>{step.label}</span>
                <span className={styles.stepSub}>{step.sub}</span>
              </div>
            </span>
          ))}
        </div>
      </section>

      {/* Why procedural graphs */}
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Why Procedural Graphs?</h3>
        <div className={styles.whyGrid}>
          <div className={styles.whyCard}>
            <h4 className={styles.whyCardTitle}>Structured coverage</h4>
            <p className={styles.whyCardText}>
              Every anatomical region is assessed systematically. The graph ensures no region
              is skipped and each finding is traced to a specific VLM call.
            </p>
          </div>
          <div className={styles.whyCard}>
            <h4 className={styles.whyCardTitle}>Transparent decisions</h4>
            <p className={styles.whyCardText}>
              DECIDE nodes make the procedure adaptive: a guidance LLM and controller choose
              whether to zoom in, run a second read, or proceed, with every decision logged.
            </p>
          </div>
          <div className={styles.whyCard}>
            <h4 className={styles.whyCardTitle}>Evidence-based reports</h4>
            <p className={styles.whyCardText}>
              Reports are rendered from structured evidence records, not free-text generation.
              Every sentence traces back to specific findings and VLM calls.
            </p>
          </div>
          <div className={styles.whyCard}>
            <h4 className={styles.whyCardTitle}>Built-in verification</h4>
            <p className={styles.whyCardText}>
              Conflict resolution, bilateral merge, and a final check ensure internal
              consistency before the report is finalised.
            </p>
          </div>
        </div>
      </section>

      {/* Stats */}
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>At a Glance</h3>
        <div className={styles.statsGrid}>
          {STATS.map((s) => (
            <div key={s.label} className={styles.statCard}>
              <p className={styles.statNumber}>{s.number}</p>
              <p className={styles.statLabel}>{s.label}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Arms comparison */}
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Three Experimental Arms</h3>
        <div className={styles.armsGrid}>
          <div className={styles.armCard}>
            <h4 className={styles.armName}>Arm A</h4>
            <p className={styles.armSub}>Single pass</p>
            <p className={styles.armDesc}>
              One free-text VLM call per study. The VLM sees the full chest X-ray and writes
              the Findings section directly. The simplest baseline.
            </p>
          </div>
          <div className={styles.armCard}>
            <h4 className={styles.armName}>Arm B</h4>
            <p className={styles.armSub}>Agent loop (no graph)</p>
            <p className={styles.armDesc}>
              An agent loop without a procedural graph. The VLM drafts findings, then a
              guidance LLM and controller decide whether to zoom or run a second read before
              revising.
            </p>
          </div>
          <div className={`${styles.armCard ?? ""} ${styles.armCardHighlight ?? ""}`}>
            <h4 className={styles.armName}>Arm D</h4>
            <p className={styles.armSub}>Procedural graph</p>
            <p className={styles.armDesc}>
              The main approach. A procedural graph defines which regions to assess, in what
              order, with optional zooms, probes, and second reads. Region-by-region
              structured output is parsed, verified, and rendered into a traceable report.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
