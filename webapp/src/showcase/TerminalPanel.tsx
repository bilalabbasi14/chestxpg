import { useEffect, useState } from "react";

import type { CallRecord } from "../study/types";
import styles from "./terminal.module.css";

export interface TerminalPanelProps {
  calls: CallRecord[];
  isAnimating: boolean;
}

function truncate(text: string, max: number): string {
  return text.length > max ? text.slice(0, max) + "…" : text;
}

function AnimatedText({ text }: { text: string }) {
  const [shown, setShown] = useState(0);

  useEffect(() => {
    let i = 0;
    const id = setInterval(() => {
      i += 3;
      if (i >= text.length) {
        setShown(text.length);
        clearInterval(id);
      } else {
        setShown(i);
      }
    }, 16);
    return () => { clearInterval(id); };
  }, [text]);

  return (
    <span className={styles.response}>
      {text.slice(0, shown)}
      {shown < text.length && <span className={styles.cursor} />}
    </span>
  );
}

function TypewriterText({ text, active }: { text: string; active: boolean }) {
  if (!active) {
    return <span className={styles.response}>{text}</span>;
  }
  return <AnimatedText key={text} text={text} />;
}

export function TerminalPanel({ calls, isAnimating }: TerminalPanelProps) {
  if (calls.length === 0) {
    return (
      <div className={styles.terminal}>
        <div className={styles.header}>
          <div className={styles.dots}>
            <span className={`${styles.dot ?? ""} ${styles.dotRed ?? ""}`} />
            <span className={`${styles.dot ?? ""} ${styles.dotYellow ?? ""}`} />
            <span className={`${styles.dot ?? ""} ${styles.dotGreen ?? ""}`} />
          </div>
          <span className={styles.title}>VLM Call</span>
        </div>
        <div className={styles.empty}>No model calls at this step.</div>
      </div>
    );
  }

  const last = calls[calls.length - 1];
  if (last == null) return null;
  const call = last;
  const parsed =
    call.parsed_output != null
      ? JSON.stringify(call.parsed_output, null, 2)
      : null;

  return (
    <div className={styles.terminal}>
      <div className={styles.header}>
        <div className={styles.dots}>
          <span className={`${styles.dot ?? ""} ${styles.dotRed ?? ""}`} />
          <span className={`${styles.dot ?? ""} ${styles.dotYellow ?? ""}`} />
          <span className={`${styles.dot ?? ""} ${styles.dotGreen ?? ""}`} />
        </div>
        <span className={styles.title}>VLM Call · {call.template_id}</span>
      </div>
      <div className={styles.body}>
        <div className={styles.row}>
          <div className={styles.label}>Template</div>
          <div className={styles.value}>
            <span className={styles.prompt}>{call.template_id}</span>
          </div>
        </div>
        {parsed != null && (
          <div className={styles.row}>
            <div className={styles.label}>Parsed Response</div>
            <div className={styles.value}>
              <TypewriterText text={truncate(parsed, 800)} active={isAnimating} />
            </div>
          </div>
        )}
        {parsed == null && call.raw_output !== "" && (
          <div className={styles.row}>
            <div className={styles.label}>Raw Output</div>
            <div className={styles.value}>
              <TypewriterText text={truncate(call.raw_output, 500)} active={isAnimating} />
            </div>
          </div>
        )}
      </div>
      <div className={styles.meta}>
        <span className={styles.metaItem}>
          {call.model_id}
        </span>
        <span className={styles.metaItem}>
          {call.status}
        </span>
        <span className={styles.metaItem}>
          {call.latency_s}s
        </span>
        <span className={styles.metaItem}>
          {call.tokens_in} in / {call.tokens_out} out
        </span>
      </div>
    </div>
  );
}
