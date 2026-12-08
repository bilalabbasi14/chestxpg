"""Prepare the showcase demo images from public NIH ChestX-ray14 files (decision 0013
amendment 2026-12-08).

The showcase cases are SIMULATED: their findings are scripted (scripts/demo_run.py).
Each case shows one public, non-MIMIC frontal radiograph chosen to illustrate its scripted
findings; "multiple-findings" reuses the pneumothorax case's radiograph, whose NIH labels list
several findings. This script converts the chosen NIH PNGs to JPEG, cuts the two hemithorax
crops with the pipeline's own crop geometry (`chestxpg.models.images.hemithorax_box`), and
writes the provenance and the credit the dataset asks for to
webapp/public/demo/image-sources.json.

    uv run --with pillow python scripts/prepare_showcase_images.py --nih-images DIR

DIR is a folder of NIH ChestX-ray14 PNGs (the dataset's `images/` archives, extracted). The
NIH images carry no use restriction; the dataset asks for a link to its download site, a
citation of the CVPR 2017 paper and an acknowledgement of the NIH Clinical Center. Never
point this script at MIMIC-CXR files: MIMIC images are never shown in the web app.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from chestxpg.models.images import CROP_LEFT, CROP_RIGHT, hemithorax_box

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "webapp" / "public" / "demo"
JPEG_QUALITY = 85

CREDIT: dict[str, str] = {
    "dataset": "NIH ChestX-ray14",
    "provider": "NIH Clinical Center",
    "url": "https://nihcc.app.box.com/v/ChestXray-NIHCC",
    "citation": (
        "Wang X, Peng Y, Lu L, Lu Z, Bagheri M, Summers RM. ChestX-ray8: Hospital-scale Chest "
        "X-ray Database and Benchmarks on Weakly-Supervised Classification and Localization of "
        "Common Thorax Diseases. IEEE CVPR 2017, pp. 3462-3471."
    ),
}

# One NIH image per showcase case, chosen on its NIH label (text-mined from the report) and a
# visual check of the side; "bbox" says the dataset has a radiologist box for the finding.
SOURCES: dict[str, dict[str, Any]] = {
    "normal": {
        "nih_image": "00000002_000.png",
        "nih_labels": "No Finding",
        "view": "PA",
        "bbox": False,
    },
    "effusion-left-indeterminate": {
        "nih_image": "00000144_003.png",
        "nih_labels": "Effusion",
        "view": "PA",
        "bbox": False,
    },
    "pneumothorax-side-unspecified": {
        "nih_image": "00001248_038.png",
        "nih_labels": "Atelectasis|Effusion|Infiltration|Pneumothorax",
        "view": "PA",
        "bbox": True,
    },
    "consolidation-right-indeterminate": {
        "nih_image": "00000491_020.png",
        "nih_labels": "Consolidation",
        "view": "PA",
        "bbox": False,
    },
    "cardiomegaly-probable": {
        "nih_image": "00000845_000.png",
        "nih_labels": "Cardiomegaly",
        "view": "PA",
        "bbox": True,
    },
    "multiple-findings": {
        "nih_image": "00001248_038.png",
        "nih_labels": "Atelectasis|Effusion|Infiltration|Pneumothorax",
        "view": "PA",
        "bbox": True,
    },
}

PROCESSING = (
    "NIH PNG converted to 8-bit greyscale JPEG (quality 85) at its original size. Crops: the "
    "image halves at the vertical midline, the pipeline's hemithorax geometry; crop_left is the "
    "patient's left, the viewer's right."
)


def image_sources() -> dict[str, Any]:
    """The provenance file's content: the credit, the processing and one entry per case."""
    cases = {
        name: {
            **src,
            "files": {
                "full": f"/demo/cases/{name}/full.jpg",
                "crop_left": f"/demo/cases/{name}/crop_left.jpg",
                "crop_right": f"/demo/cases/{name}/crop_right.jpg",
            },
        }
        for name, src in SOURCES.items()
    }
    return {
        "note": "SIMULATED cases: the findings are scripted, not read from these images.",
        "credit": CREDIT,
        "processing": PROCESSING,
        "cases": cases,
    }


def write_case(nih_images: Path, name: str, out_dir: Path) -> list[Path]:
    """Write full.jpg, crop_left.jpg and crop_right.jpg for one case; return their paths."""
    from PIL import Image  # run with `uv run --with pillow`; not a project dependency

    src = nih_images / SOURCES[name]["nih_image"]
    with Image.open(src) as opened:
        image = opened.convert("L")
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for stem, crop in (("full", None), ("crop_left", CROP_LEFT), ("crop_right", CROP_RIGHT)):
        part = image.crop(hemithorax_box(image.width, image.height, crop))
        path = out_dir / f"{stem}.jpg"
        part.save(path, "JPEG", quality=JPEG_QUALITY, optimize=True)
        written.append(path)
    return written


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--nih-images", type=Path, required=True, help="folder of NIH ChestX-ray14 PNGs"
    )
    args = parser.parse_args(argv)
    missing = [
        s["nih_image"] for s in SOURCES.values() if not (args.nih_images / s["nih_image"]).is_file()
    ]
    if missing:
        print(f"missing in {args.nih_images}: {', '.join(missing)}", file=sys.stderr)
        return 1
    for name in SOURCES:
        for path in write_case(args.nih_images, name, DEMO_DIR / "cases" / name):
            print(f"wrote {path.relative_to(ROOT).as_posix()}")
    sources_path = DEMO_DIR / "image-sources.json"
    text = json.dumps(image_sources(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    sources_path.write_bytes(text.encode())
    print(f"wrote {sources_path.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
