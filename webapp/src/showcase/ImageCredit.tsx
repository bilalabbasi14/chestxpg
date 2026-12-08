// Credit for the showcase images (decision 0013 amendment 2026-12-08). The NIH ChestX-ray14
// images carry no use restriction; the dataset asks for a link to its download site, a citation
// of the CVPR 2017 paper and an acknowledgement of the NIH Clinical Center.
import styles from "./imageCredit.module.css";

const NIH_URL = "https://nihcc.app.box.com/v/ChestXray-NIHCC";

export interface ImageCreditProps {
  /** For a page that shows several cases' images (the gallery). */
  plural?: boolean;
}

export function ImageCredit({ plural = false }: ImageCreditProps) {
  return (
    <p className={styles.credit}>
      {plural
        ? "Simulated cases: the findings are scripted, not read from these images. Images from the"
        : "Simulated case: the findings are scripted, not read from this image. Image from the"}{" "}
      <a href={NIH_URL} target="_blank" rel="noreferrer">
        NIH ChestX-ray14
      </a>{" "}
      dataset, provided by the NIH Clinical Center (Wang et al., ChestX-ray8, IEEE CVPR 2017,
      pp. 3462–3471).
    </p>
  );
}
