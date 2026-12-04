import { Link, useParams } from "react-router";

import { AsyncView } from "../ui/AsyncView";
import { useAsync } from "../ui/useAsync";
import { useDemoData } from "./demoData";
import { ShowcasePlayback } from "./ShowcasePlayback";
import styles from "./landing.module.css";

export function DemoPlaybackPage() {
  const { caseId } = useParams<{ caseId: string }>();
  const { loadCase } = useDemoData();

  const demoCase = useAsync(
    () => (caseId ? loadCase(caseId) : Promise.reject(new Error("No case ID"))),
    [caseId],
  );

  return (
    <div className={styles.page}>
      <nav style={{ marginBottom: "1rem" }}>
        <Link to="/demo">{"← Demo Cases"}</Link>
      </nav>
      <AsyncView state={demoCase}>
        {(dc) => (
          <>
            <h2>{dc.meta.name}</h2>
            <p style={{ color: "#475467", marginBottom: "1.5rem" }}>{dc.meta.description}</p>
            <ShowcasePlayback demoCase={dc} />
          </>
        )}
      </AsyncView>
    </div>
  );
}
