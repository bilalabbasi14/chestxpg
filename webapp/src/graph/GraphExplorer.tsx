import { useMemo, useState } from "react";

import type { AsyncState } from "../ui/useAsync";
import { DetailPanel } from "./DetailPanel";
import { toElements } from "./elements";
import { GraphCanvas } from "./GraphCanvas";
import styles from "./graph.module.css";
import { GraphHeaderView } from "./GraphHeaderView";
import type { GraphDetail, Highlight, Selection, ValidationReport } from "./types";
import { ValidationPanel } from "./ValidationPanel";

export interface GraphExplorerProps {
  detail: GraphDetail;
  validation: AsyncState<ValidationReport>;
}

function firstOf(highlight: Highlight): Selection | null {
  const [node] = highlight.nodes;
  if (node !== undefined) return { kind: "node", id: node };
  const [edge] = highlight.edges;
  return edge === undefined ? null : { kind: "edge", id: edge };
}

/** The graph explorer (design §3.1): header, canvas, the selected element's details and
 * the validation panel; picking a failure selects and highlights its node or edge. */
export function GraphExplorer({ detail, validation }: GraphExplorerProps) {
  const { graph, header } = detail;
  const elements = useMemo(() => toElements(graph), [graph]);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [highlight, setHighlight] = useState<Highlight | null>(null);

  const pick = (next: Highlight | null) => {
    setHighlight(next);
    setSelection(next === null ? null : firstOf(next));
  };
  const select = (next: Selection | null) => {
    setSelection(next);
    setHighlight(null);
  };

  return (
    <section>
      <GraphHeaderView header={header} />
      <div className={styles.explorer}>
        <GraphCanvas
          nodes={elements.nodes}
          edges={elements.edges}
          selection={selection}
          highlight={highlight}
          onSelect={select}
        />
        <div className={styles.side}>
          <DetailPanel graph={graph} selection={selection} />
          <ValidationPanel
            graph={graph}
            validation={validation}
            active={highlight}
            onPick={pick}
          />
        </div>
      </div>
    </section>
  );
}
