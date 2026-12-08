import { useMemo, useState } from "react";

import styles from "./imageViewer.module.css";
import { REGION_OVERLAYS, type RegionOverlay } from "./regionOverlays";
import type { DemoCaseImages } from "./types";

export interface ImageViewerProps {
  images: DemoCaseImages;
  activeRegion: string | null;
  crop: "full" | "left" | "right";
}

function regionFill(overlay: RegionOverlay, active: boolean): string {
  if (active) return overlay.color.replace(/[\d.]+\)$/, "0.4)");
  return overlay.color;
}

function regionStroke(active: boolean): string {
  return active ? "rgba(255,255,255,0.8)" : "transparent";
}

export function ImageViewer({ images, activeRegion, crop }: ImageViewerProps) {
  const src = crop === "left" ? images.crop_left : crop === "right" ? images.crop_right : images.full;
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const failed = failedSrc === src;

  const overlays = useMemo(
    () => (crop === "full" && !failed ? REGION_OVERLAYS : []),
    [crop, failed],
  );

  return (
    <div className={styles.viewer}>
      {failed ? (
        <div className={styles.placeholder} role="img" aria-label="Chest X-ray not available">
          Image not available
        </div>
      ) : (
        <img
          className={crop === "full" ? styles.image : `${styles.image ?? ""} ${styles.imageCrop ?? ""}`}
          src={src}
          alt="Chest X-ray"
          draggable={false}
          onError={() => { setFailedSrc(src); }}
        />
      )}
      {overlays.length > 0 && (
        <svg
          className={styles.overlay}
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
        >
          {overlays.map((o) => {
            const active = o.id === activeRegion;
            return (
              <g key={o.id} className={active ? styles.regionActive : undefined}>
                <polygon
                  className={styles.regionPoly}
                  points={o.polygon}
                  fill={regionFill(o, active)}
                  stroke={regionStroke(active)}
                  strokeWidth={active ? 0.5 : 0}
                />
                {active && (
                  <text
                    className={styles.regionLabel}
                    x={o.labelX}
                    y={o.labelY}
                    fill="#fff"
                  >
                    {o.label}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      )}
      <div className={styles.badge}>
        <span className={styles.badgeItem}>Simulated</span>
      </div>
      {crop !== "full" && (
        <span className={styles.cropLabel}>
          {crop === "left" ? "Left hemithorax" : "Right hemithorax"}
        </span>
      )}
    </div>
  );
}
