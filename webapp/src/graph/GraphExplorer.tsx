import { useMemo, useState } from "react";

import type { AsyncState } from "../ui/useAsync";
import { DetailPanel } from "./DetailPanel";
import { toElements } from "./elements";
import { GraphCanvas } from "./GraphCanvas";
import styles from "./graph.module.css";
import { GraphHeaderView } from "./GraphHeaderView";
import type { GraphDetail, Selection, ValidationReport } from "./types";

export interface GraphExplorerProps {
  detail: GraphDetail;
  validation: AsyncState<ValidationReport>;
}

/** The graph explorer (design §3.1): header, canvas and the selected element's details. */
export function GraphExplorer({ detail }: GraphExplorerProps) {
  const { graph, header } = detail;
  const elements = useMemo(() => toElements(graph), [graph]);
  const [selection, setSelection] = useState<Selection | null>(null);
  return (
    <section>
      <GraphHeaderView header={header} />
      <div className={styles.explorer}>
        <GraphCanvas
          nodes={elements.nodes}
          edges={elements.edges}
          selection={selection}
          onSelect={setSelection}
        />
        <div className={styles.side}>
          <DetailPanel graph={graph} selection={selection} />
        </div>
      </div>
    </section>
  );
}
