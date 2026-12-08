"""The showcase demo cases ship the images their bundles name (decision 0013 amendment
2026-12-08). Every case's full image and hemithorax crops exist as JPEGs under webapp/public,
the crops are the image's halves, and image-sources.json gives each image's NIH provenance and
the credit the dataset asks for."""

import importlib.util
import json
import struct
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.conftest import REPO_ROOT

PUBLIC = REPO_ROOT / "webapp" / "public"
DEMO = PUBLIC / "demo"
SCRIPT = REPO_ROOT / "scripts" / "prepare_showcase_images.py"


@cache
def preparer() -> ModuleType:
    spec = importlib.util.spec_from_file_location("prepare_showcase_images", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def case_ids() -> list[str]:
    return [c["id"] for c in load(DEMO / "manifest.json")["cases"]]


def jpeg_size(path: Path) -> tuple[int, int]:
    """(width, height) from the JPEG's start-of-frame marker."""
    data = path.read_bytes()
    assert data[:3] == b"\xff\xd8\xff", f"{path} is not a JPEG"
    i = 2
    while i < len(data):
        marker, length = data[i + 1], struct.unpack(">H", data[i + 2 : i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            height, width = struct.unpack(">HH", data[i + 5 : i + 9])
            return width, height
        i += 2 + length
    raise AssertionError(f"{path} has no start-of-frame marker")


@pytest.mark.parametrize("case", case_ids())
def test_every_image_a_case_names_is_a_jpeg_on_disk(case: str) -> None:
    images = load(DEMO / "cases" / case / "case.json")["images"]
    assert set(images) == {"full", "crop_left", "crop_right"}
    for url in images.values():
        path = PUBLIC / url.lstrip("/")
        assert path.is_file(), f"{case}: {url} is missing"
        jpeg_size(path)


@pytest.mark.parametrize("case", case_ids())
def test_the_crops_are_the_image_halves_at_the_midline(case: str) -> None:
    folder = DEMO / "cases" / case
    full_w, full_h = jpeg_size(folder / "full.jpg")
    left_w, left_h = jpeg_size(folder / "crop_left.jpg")
    right_w, right_h = jpeg_size(folder / "crop_right.jpg")
    assert left_h == right_h == full_h
    assert left_w + right_w == full_w
    assert abs(left_w - right_w) <= 1


def test_image_sources_cover_every_case_with_the_nih_credit() -> None:
    sources = load(DEMO / "image-sources.json")
    assert sorted(sources["cases"]) == sorted(case_ids())
    credit = sources["credit"]
    assert credit["dataset"] == "NIH ChestX-ray14"
    assert credit["provider"] == "NIH Clinical Center"
    assert credit["url"].startswith("https://nihcc.app.box.com/")
    assert "CVPR 2017" in credit["citation"]
    assert "scripted" in sources["note"]
    for case, entry in sources["cases"].items():
        assert entry["files"] == load(DEMO / "cases" / case / "case.json")["images"]
        assert entry["nih_image"].endswith(".png")


def test_the_committed_sources_file_equals_the_preparer_output() -> None:
    module = preparer()
    assert load(DEMO / "image-sources.json") == module.image_sources()
    assert sorted(module.SOURCES) == sorted(case_ids())
