import { Link } from "react-router";

import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import { useDemoData } from "./demoData";
import styles from "./gallery.module.css";
import type { DemoCaseSummary } from "./types";

function CaseCard({ c }: { c: DemoCaseSummary }) {
  return (
    <Link to={`/demo/${encodeURIComponent(c.id)}`} className={styles.card}>
      <div className={styles.cardImagePlaceholder}>Chest X-ray preview</div>
      <div className={styles.cardBody}>
        <h3 className={styles.cardName}>{c.name}</h3>
        <p className={styles.cardDesc}>{c.description}</p>
        {c.findings.length > 0 && (
          <div className={styles.cardFindings}>
            {c.findings.map((f) => (
              <span key={f} className={styles.findingTag}>
                {f}
              </span>
            ))}
          </div>
        )}
        <span className={styles.cardMeta}>{c.stepCount} pipeline steps</span>
      </div>
    </Link>
  );
}

export function DemoGalleryPage() {
  const demo = useDemoData();
  const manifest = useAsync(() => demo.manifest(), [demo]);

  return (
    <div className={styles.page}>
      <h2 className={styles.title}>Demo Cases</h2>
      <p className={styles.subtitle}>
        Pre-recorded pipeline simulations on public chest X-ray images. Each case walks
        through the full procedural graph — from initial quality check through region-by-region
        assessment to the final verified report. Select a case to see the step-by-step
        playback.
      </p>
      <AsyncView state={manifest}>
        {(m) => (
          <div className={styles.grid}>
            {m.cases.map((c) => (
              <CaseCard key={c.id} c={c} />
            ))}
          </div>
        )}
      </AsyncView>
    </div>
  );
}
