// The images a real-model live run can read: the server's images folder, by file name
// (decision 0013 amendment 2026-12-09). The page never shows them; it names one to read.
import { useEffect, useState } from "react";

export interface LiveImage {
  /** The SHA-256 of the image's bytes, the reference a run names. */
  ref: string;
  name: string;
}

/** The body of a live run request: a scripted scenario, or the image a real model reads. */
export function runRequestBody(scenario: string, imageRef: string | null): string {
  return JSON.stringify(imageRef === null ? { scenario } : { scenario, image_ref: imageRef });
}

/** The server's images, in file-name order; empty until loaded, or when `enabled` is false. */
export function useLiveImages(enabled: boolean): LiveImage[] {
  const [images, setImages] = useState<LiveImage[]>([]);

  useEffect(() => {
    if (!enabled) return;
    let current = true;
    fetch("/api/v1/live/images")
      .then(async (response) => {
        if (!response.ok) return;
        const data = (await response.json()) as LiveImage[];
        if (current) setImages([...data].sort((a, b) => a.name.localeCompare(b.name)));
      })
      .catch(() => {
        // the picker stays empty; starting a run without an image uses the server's first
      });
    return () => {
      current = false;
    };
  }, [enabled]);

  return images;
}
