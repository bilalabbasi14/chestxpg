import { Handle, Position, type NodeProps } from "@xyflow/react";

import type { FlowNode } from "./elements";
import styles from "./graph.module.css";
import { HIGHLIGHT_COLOUR, SELECTED_COLOUR, nodeStyle } from "./styles";

/** One graph node, shaped by its role (pill, rectangle, diamond, parallelogram). The
 * selection and validation emphasis come in `data` (decorated by the canvas). */
export function GraphNodeView({ data }: NodeProps<FlowNode>) {
  const box = nodeStyle(data.kind);
  const emphasis = data.highlighted === true ? "highlighted" : data.selected === true ? "selected" : null;
  const lines = (
    <div className={styles.lines}>
      {data.lines.map((line, i) => (
        <div key={i} className={styles.line}>
          {line}
        </div>
      ))}
    </div>
  );
  const handles = (
    <>
      <Handle type="target" position={Position.Top} isConnectable={false} />
      <Handle type="source" position={Position.Bottom} isConnectable={false} />
    </>
  );
  if (data.kind === "decide") {
    const outline = emphasis === null ? box.borderColor : emphasis === "highlighted" ? HIGHLIGHT_COLOUR : SELECTED_COLOUR;
    return (
      <div className={`${styles.node ?? ""} ${styles.decide ?? ""}`}>
        <div className={styles.decideOutline} style={{ background: outline }} />
        <div className={styles.decideFill} style={{ background: box.background }}>
          {lines}
        </div>
        {handles}
      </div>
    );
  }
  return (
    <div
      className={`${styles.node ?? ""} ${styles[data.kind] ?? ""} ${emphasis === null ? "" : (styles[emphasis] ?? "")}`}
      style={box}
    >
      {lines}
      {handles}
    </div>
  );
}
