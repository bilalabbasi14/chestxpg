import { useCallback, useState, type DragEvent } from "react";

import styles from "./imageSelector.module.css";

export interface ImageSelectorProps {
  onSelect: (source: string) => void;
  selected: string;
}

const DEMO_IMAGES = [
  { id: "normal", label: "Normal", src: "/demo/cases/normal/full.jpg" },
  { id: "effusion", label: "Effusion", src: "/demo/cases/effusion-left-indeterminate/full.jpg" },
  { id: "pneumothorax", label: "Pneumothorax", src: "/demo/cases/pneumothorax-side-unspecified/full.jpg" },
  { id: "consolidation", label: "Consolidation", src: "/demo/cases/consolidation-right-indeterminate/full.jpg" },
  { id: "cardiomegaly", label: "Cardiomegaly", src: "/demo/cases/cardiomegaly-probable/full.jpg" },
] as const;

export function ImageSelector({ onSelect, selected }: ImageSelectorProps) {
  const [dragging, setDragging] = useState(false);

  const onDragOver = useCallback((e: DragEvent) => {
    e.preventDefault();
    setDragging(true);
  }, []);

  const onDragLeave = useCallback(() => {
    setDragging(false);
  }, []);

  const onDrop = useCallback(
    (e: DragEvent) => {
      e.preventDefault();
      setDragging(false);
      const file = e.dataTransfer.files[0];
      if (file?.type.startsWith("image/")) {
        const url = URL.createObjectURL(file);
        onSelect(url);
      }
    },
    [onSelect],
  );

  return (
    <div className={styles.selector}>
      <h4 className={styles.selectorTitle}>Select an Image</h4>
      <div className={styles.gallery}>
        {DEMO_IMAGES.map((img) => (
          <img
            key={img.id}
            className={`${styles.thumb ?? ""} ${selected === img.src ? (styles.thumbSelected ?? "") : ""}`}
            src={img.src}
            alt={img.label}
            title={img.label}
            onClick={() => { onSelect(img.src); }}
          />
        ))}
      </div>
      <div
        className={`${styles.dropzone ?? ""} ${dragging ? (styles.dropzoneActive ?? "") : ""}`}
        onDragOver={onDragOver}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
      >
        Drag and drop a chest X-ray image here
      </div>
      <p className={styles.disclaimer}>
        Uploaded images are processed locally and not stored. Never upload images containing
        patient-identifiable information.
      </p>
    </div>
  );
}
