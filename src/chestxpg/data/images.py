"""One frontal image per study (spec v0.7 §8.2, as adapted to MIMIC-CXR; decision 0014)."""

from collections.abc import Iterable

from chestxpg.data.readers import ImageRow

# DRAFT(spec§8.2): frontal image choice. Exactly these ViewPosition values, PA before AP, then
# the lowest dicom_id as a string; a blank or any other view is not frontal.
FRONTAL_VIEWS = ("PA", "AP")


def choose_frontal(images: Iterable[ImageRow]) -> ImageRow | None:
    """The study's chosen frontal image, or None if it has no PA or AP image."""
    frontal = [image for image in images if image.view_position in FRONTAL_VIEWS]
    return min(
        frontal,
        key=lambda image: (FRONTAL_VIEWS.index(image.view_position), image.dicom_id),
        default=None,
    )
