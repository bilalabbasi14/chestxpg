"""Frontal image choice and the documented path layout (spec v0.7 §8.2; decision 0014)."""

import pytest

images = pytest.importorskip("chestxpg.data.images")
readers = pytest.importorskip("chestxpg.data.readers")
layout = pytest.importorskip("chestxpg.data.layout")
choose_frontal = images.choose_frontal
ImageRow = readers.ImageRow

pytestmark = pytest.mark.integrity


def _image(dicom: str, view: str) -> "ImageRow":
    return ImageRow(dicom_id=dicom, subject_id="90000001", study_id="70000001", view_position=view)


def test_pa_comes_before_ap_whatever_the_dicom_id() -> None:
    chosen = choose_frontal([_image("a", "AP"), _image("z", "PA")])

    assert chosen.dicom_id == "z"


def test_lowest_dicom_id_within_the_view() -> None:
    chosen = choose_frontal([_image("c", "PA"), _image("a", "PA"), _image("b", "PA")])

    assert chosen.dicom_id == "a"


def test_lowest_dicom_id_among_ap_images_when_there_is_no_pa() -> None:
    chosen = choose_frontal([_image("b", "AP"), _image("a", "AP"), _image("0", "LATERAL")])

    assert chosen.dicom_id == "a"


def test_input_order_does_not_matter() -> None:
    rows = [_image("c", "AP"), _image("b", "PA"), _image("a", "LATERAL"), _image("d", "PA")]

    assert choose_frontal(rows) == choose_frontal(list(reversed(rows)))


@pytest.mark.parametrize(
    "views",
    [
        ["LATERAL"],
        ["LL", "LATERAL"],
        [""],  # a blank ViewPosition is not assumed frontal
        ["AP AXIAL"],  # exactly PA or AP
        ["PA LLD"],
        ["pa", "ap"],
    ],
)
def test_no_frontal_image(views: list[str]) -> None:
    rows = [_image(f"d{i}", view) for i, view in enumerate(views)]

    assert choose_frontal(rows) is None


def test_image_path_follows_the_documented_layout() -> None:
    assert layout.image_path("90000001", "70000001", "abc-1") == (
        "files/p90/p90000001/s70000001/abc-1.jpg"
    )


def test_report_path_follows_the_documented_layout() -> None:
    assert layout.report_path("90000001", "70000001") == "files/p90/p90000001/s70000001.txt"
