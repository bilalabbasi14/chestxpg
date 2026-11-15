"""Images for the VLM backend (spec v0.7 §3.2 "Crop geometry and laterality", §4.1, §8.3;
decision 0016).

An image is known by the SHA-256 of its file's bytes, the `image_ref` a request carries, so no
path reaches a log. The crop tool is code with fixed geometry: the two hemithorax crops, named
by patient side. On a frontal radiograph in standard display the patient's right is on the
viewer's left, so `crop:right` is the image's left part. Crops are cut at the original
resolution (§8.3). Images are decoded with Pillow, from the `models` extra, imported only when
an image is loaded.
"""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chestxpg.models.errors import ModelConfigError

IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg"})
CROP_RIGHT, CROP_LEFT = "crop:right", "crop:left"  # the graph's input names (§3.1, §3.2)

# DRAFT(spec§3.2): the hemithorax crops are the image's halves at the vertical midline, full
# height. The spec fixes "fixed fractions of the image" and the patient-side mapping, not the
# fractions; P0 sets them after its orientation check.
MIDLINE_FRACTION = 0.5


def hemithorax_box(width: int, height: int, crop: str | None) -> tuple[int, int, int, int]:
    """(left, upper, right, lower) pixels of the crop; the whole image for None."""
    split = round(width * MIDLINE_FRACTION)
    if crop is None:
        return (0, 0, width, height)
    if crop == CROP_RIGHT:  # the patient's right: the viewer's left
        return (0, 0, split, height)
    if crop == CROP_LEFT:
        return (split, 0, width, height)
    raise ValueError(f"unknown crop {crop!r}; the crops are {CROP_RIGHT!r} and {CROP_LEFT!r}")


@dataclass(frozen=True)
class ImageStore:
    """The images of one folder (recursively), by the hash of their bytes. Identical files are
    one image."""

    _paths: dict[str, Path]

    @classmethod
    def from_directory(cls, folder: Path) -> "ImageStore":
        paths: dict[str, Path] = {}
        files = sorted(p for p in folder.rglob("*") if p.is_file())
        for path in files:
            if path.suffix.lower() in IMAGE_SUFFIXES:
                paths.setdefault(hashlib.sha256(path.read_bytes()).hexdigest(), path)
        if not paths:
            raise ModelConfigError("the image folder holds no images (.png, .jpg, .jpeg)")
        return cls(paths)

    @classmethod
    def from_files(cls, files: Iterable[Path]) -> "ImageStore":
        """Exactly the given image files, by the hash of their bytes: for a dataset tree too
        large to read whole, where a run gives its studies' files (decision 0018). Raises
        `ModelConfigError` for no files, and `OSError` for a file that cannot be read."""
        paths: dict[str, Path] = {}
        for path in files:
            paths.setdefault(hashlib.sha256(path.read_bytes()).hexdigest(), path)
        if not paths:
            raise ModelConfigError("no images given")
        return cls(paths)

    def refs(self) -> list[str]:
        return sorted(self._paths)

    def path(self, image_ref: str) -> Path:
        return self._paths[image_ref]

    def load(self, image_ref: str, crop: str | None) -> Any:
        """The image, or its crop, as an RGB Pillow image."""
        from PIL import Image  # the `models` extra

        with Image.open(self._paths[image_ref]) as opened:
            image = opened.convert("RGB")
        return image.crop(hemithorax_box(image.width, image.height, crop))
