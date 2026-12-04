/**
 * Approximate SVG polygon overlays for the 7 anatomical regions of a PA chest X-ray.
 * Coordinates are percentages (0–100) relative to the image dimensions.
 * These are illustrative, not diagnostic — they show roughly where each region sits.
 */

export interface RegionOverlay {
  id: string;
  label: string;
  polygon: string;
  color: string;
  labelX: number;
  labelY: number;
}

export const REGION_OVERLAYS: RegionOverlay[] = [
  {
    id: "airway_mediastinum",
    label: "Airway & Mediastinum",
    polygon: "42,8 58,8 60,45 55,50 45,50 40,45",
    color: "rgba(139, 92, 246, 0.18)",
    labelX: 50,
    labelY: 18,
  },
  {
    id: "lung_right",
    label: "Right Lung",
    polygon: "12,15 40,12 42,45 40,70 35,78 20,80 12,65",
    color: "rgba(59, 130, 246, 0.18)",
    labelX: 27,
    labelY: 42,
  },
  {
    id: "lung_left",
    label: "Left Lung",
    polygon: "60,12 88,15 88,65 80,80 65,78 58,70 58,45",
    color: "rgba(59, 130, 246, 0.18)",
    labelX: 73,
    labelY: 42,
  },
  {
    id: "pleura",
    label: "Pleura",
    polygon: "10,65 20,80 35,82 40,75 42,70 58,70 60,75 65,82 80,80 90,65 88,68 80,83 65,85 58,78 42,78 35,85 20,83 12,68",
    color: "rgba(234, 179, 8, 0.18)",
    labelX: 50,
    labelY: 80,
  },
  {
    id: "heart",
    label: "Heart",
    polygon: "38,42 55,38 62,50 60,65 50,72 40,68 35,55",
    color: "rgba(239, 68, 68, 0.18)",
    labelX: 48,
    labelY: 55,
  },
  {
    id: "bones_soft_tissue",
    label: "Bones & Soft Tissue",
    polygon: "5,5 15,5 15,12 12,15 10,25 8,55 10,70 15,82 18,88 20,92 25,95 75,95 80,92 82,88 85,82 90,70 92,55 90,25 88,15 85,12 85,5 95,5 95,100 5,100",
    color: "rgba(107, 114, 128, 0.12)",
    labelX: 50,
    labelY: 96,
  },
  {
    id: "devices",
    label: "Devices",
    polygon: "42,5 58,5 58,12 42,12",
    color: "rgba(16, 185, 129, 0.18)",
    labelX: 50,
    labelY: 8,
  },
];

export function overlayById(id: string): RegionOverlay | undefined {
  return REGION_OVERLAYS.find((o) => o.id === id);
}
