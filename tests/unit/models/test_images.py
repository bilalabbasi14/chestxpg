"""Images for the VLM backend (spec v0.7 §3.2 "Crop geometry and laterality", §4.1; decision
0016): an image is known by the SHA-256 of its file (the request's `image_ref`), and the
hemithorax crops are named by patient side, the patient's right on the viewer's left. The
crop fractions are a placeholder until P0 sets them."""

import hashlib
from pathlib import Path

import pytest

from chestxpg.models import ImageStore, ModelConfigError, hemithorax_box


def _write(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def test_images_are_known_by_the_hash_of_their_bytes(tmp_path: Path) -> None:
    one = _write(tmp_path / "b.png", b"image one")
    two = _write(tmp_path / "a.JPG", b"image two")
    _write(tmp_path / "notes.txt", b"not an image")

    store = ImageStore.from_directory(tmp_path)

    assert store.refs() == sorted(
        [hashlib.sha256(b"image one").hexdigest(), hashlib.sha256(b"image two").hexdigest()]
    )
    assert store.path(hashlib.sha256(b"image one").hexdigest()) == one
    assert store.path(hashlib.sha256(b"image two").hexdigest()) == two


def test_the_same_image_twice_is_one_image(tmp_path: Path) -> None:
    _write(tmp_path / "a.png", b"same")
    _write(tmp_path / "b.png", b"same")

    assert len(ImageStore.from_directory(tmp_path).refs()) == 1


def test_an_unknown_image_ref_is_an_error(tmp_path: Path) -> None:
    _write(tmp_path / "a.png", b"one")

    with pytest.raises(KeyError):
        ImageStore.from_directory(tmp_path).path("0" * 64)


def test_a_store_of_given_files_knows_only_them(tmp_path: Path) -> None:
    """For a dataset tree too large to read whole: the P0 runner gives the selected
    studies' files (decision 0018)."""
    a, b, other = tmp_path / "a.jpg", tmp_path / "b.jpg", tmp_path / "other.jpg"
    for path, content in ((a, b"image a"), (b, b"image b"), (other, b"not given")):
        path.write_bytes(content)

    store = ImageStore.from_files([a, b, a])

    assert store.refs() == sorted(hashlib.sha256(c).hexdigest() for c in (b"image a", b"image b"))
    assert store.path(hashlib.sha256(b"image a").hexdigest()) == a


def test_a_store_of_no_files_is_refused() -> None:
    with pytest.raises(ModelConfigError, match="no images"):
        ImageStore.from_files([])


def test_a_folder_without_images_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ModelConfigError, match="no images"):
        ImageStore.from_directory(tmp_path)


@pytest.mark.integrity
def test_the_patient_s_right_is_on_the_viewer_s_left() -> None:
    """§3.2: crops are named by patient side; on a frontal radiograph in standard display the
    patient's right is the image's left half."""
    assert hemithorax_box(1000, 800, "crop:right") == (0, 0, 500, 800)
    assert hemithorax_box(1000, 800, "crop:left") == (500, 0, 1000, 800)
    assert hemithorax_box(1000, 800, None) == (0, 0, 1000, 800)


def test_odd_widths_split_without_losing_a_column() -> None:
    right, left = hemithorax_box(1001, 10, "crop:right"), hemithorax_box(1001, 10, "crop:left")

    assert right[2] == left[0]
    assert (right[0], left[2]) == (0, 1001)


def test_an_unknown_crop_is_an_error() -> None:
    with pytest.raises(ValueError, match="crop:upper"):
        hemithorax_box(10, 10, "crop:upper")
