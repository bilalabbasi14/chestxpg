import { regionStrip } from "./playback";
import local from "./study.module.css";
import type { State } from "./types";

/** Every region's status at a step: pending / assessed / not_assessed (design §3.4). */
export function RegionStripView({ state, coverage }: { state: State | null; coverage: string[] }) {
  return (
    <ul className={local.strip} aria-label="Regions">
      {regionStrip(state, coverage).map((cell) => (
        <li
          key={cell.region}
          data-region={cell.region}
          data-status={cell.status}
          className={local[cell.status] ?? ""}
          title={cell.status}
        >
          {cell.region}: {cell.status}
        </li>
      ))}
    </ul>
  );
}
