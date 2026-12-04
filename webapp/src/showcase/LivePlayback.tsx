import { useState } from "react";

import { ImageSelector } from "./ImageSelector";
import { useLiveMode } from "./liveMode";
import styles from "./landing.module.css";

export function LivePlayback() {
  const liveMode = useLiveMode();
  const [selectedImage, setSelectedImage] = useState("/demo/cases/normal/full.jpg");

  if (liveMode.checking) {
    return (
      <div className={styles.page}>
        <h2>Live Demo</h2>
        <p style={{ color: "#475467" }}>Checking backend availability…</p>
      </div>
    );
  }

  if (!liveMode.available) {
    return (
      <div className={styles.page}>
        <h2>Live Demo</h2>
        <div
          style={{
            padding: "1.5rem",
            border: "1px solid #e4e7ec",
            borderRadius: "0.5rem",
            background: "#f9fafb",
            maxWidth: "36rem",
          }}
        >
          <h3 style={{ margin: "0 0 0.5rem", color: "#1d2939" }}>Backend Not Available</h3>
          <p style={{ color: "#475467", lineHeight: 1.6, margin: "0 0 1rem" }}>
            {liveMode.message}
          </p>
          <p style={{ color: "#475467", lineHeight: 1.6, margin: 0 }}>
            Live inference requires the ChestXPG server running with{" "}
            <code style={{ background: "#f2f4f7", padding: "0.1rem 0.3rem", borderRadius: "0.2rem" }}>
              --live
            </code>{" "}
            and a GPU with MedGemma-4B loaded. In the meantime, explore the{" "}
            <a href="/demo" style={{ color: "#1e3a8a" }}>
              pre-recorded demo cases
            </a>{" "}
            for a full walkthrough of the pipeline.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className={styles.page}>
      <h2>Live Demo</h2>
      <p style={{ color: "#475467", marginBottom: "1.5rem" }}>
        Select or upload a chest X-ray image to run the full Arm D procedural graph pipeline
        in real time using MedGemma-4B.
      </p>
      <ImageSelector selected={selectedImage} onSelect={setSelectedImage} />
      <button
        type="button"
        style={{
          padding: "0.65rem 1.6rem",
          borderRadius: "0.4rem",
          background: "#1e3a8a",
          color: "#fff",
          fontWeight: 600,
          fontSize: "1rem",
          border: "none",
          cursor: "pointer",
        }}
      >
        Run Pipeline
      </button>
      <p style={{ fontSize: "0.8rem", color: "#667085", marginTop: "0.75rem" }}>
        Results will stream in real time as each graph node executes.
      </p>
    </div>
  );
}
