import styles from "./DisclaimerBar.module.css";

// The API's disclaimer (spec §13 item 1; decision 0013, W3). Always rendered, on every
// page and in every state; it has no close control and no prop to hide it.
export const DISCLAIMER = "Research use only — not a diagnostic device";

export function DisclaimerBar() {
  return (
    <div className={styles.bar} role="note">
      {DISCLAIMER}
    </div>
  );
}
