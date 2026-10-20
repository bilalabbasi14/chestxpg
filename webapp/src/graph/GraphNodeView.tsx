import { Handle, Position, type NodeProps } from "@xyflow/react";

import type { FlowNode } from "./elements";
import styles from "./graph.module.css";
import { DIFF_STATUS_STYLES, HIGHLIGHT_COLOUR, SELECTED_COLOUR, boxStyle, nodeStyle } from "./styles";

/** One graph node, shaped by its role (pill, rectangle, diamond, parallelogram). The
 * selection and validation emphasis come in `data` (decorated by the canvas). */
export function GraphNodeView({ data }: NodeProps<FlowNode>) {
  // on the diff page the viz diff colours replace the role colours, as in its diagram
  const box =
    data.diffStatus === undefined
      ? nodeStyle(data.kind)
      : boxStyle(DIFF_STATUS_STYLES[data.diffStatus] ?? "");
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
