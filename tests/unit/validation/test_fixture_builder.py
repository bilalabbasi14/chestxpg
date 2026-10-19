"""Drift check: the committed graph fixtures are exactly what the builder produces
(decision 0009; spec §3.4, §14 M3).

If this fails after editing `tests/fixtures/graphs/build_fixtures.py` or
`tests/fixtures/vocab/validator.yaml`, regenerate:
`uv run python tests/fixtures/graphs/build_fixtures.py`.
"""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from tests.unit.validation.conftest import GRAPHS

pytestmark = pytest.mark.integrity

BUILDER = GRAPHS / "build_fixtures.py"
NOT_BUILT = {"valid/spec_3_1_example.json"}  # the verbatim §3.1 copy


def _builder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_fixtures", BUILDER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _relative(paths: list[Path], root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in paths}


def test_committed_fixtures_match_the_builder_byte_for_byte(tmp_path: Path) -> None:
    built = _relative(_builder().build(tmp_path), tmp_path)
    committed = (
        _relative([*GRAPHS.glob("valid/*.json"), *GRAPHS.glob("invalid/*.json")], GRAPHS)
        - NOT_BUILT
    )

    assert built == committed, {"missing": built - committed, "stale": committed - built}
    stale = [
        name
        for name in sorted(built)
        if (tmp_path / name).read_bytes() != (GRAPHS / name).read_bytes()
    ]
    assert stale == [], f"regenerate the fixtures: {stale}"


def test_every_invalid_fixture_has_a_documented_builder_function() -> None:
    """Review aid: each invalid fixture has a builder function whose docstring says what it
    changes. (That it breaks exactly one check is `test_fixtures.py`'s job.)"""
    builder = _builder()
    for name, change in builder.INVALID.items():
        assert change.__doc__, name
        assert name.split("_", 1)[0] in {"I1", "I2", "I3", "I4"} | {f"B{i}" for i in range(1, 10)}
