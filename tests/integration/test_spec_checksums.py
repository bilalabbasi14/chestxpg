"""The spec checksum script (scripts/spec_checksums.py): `--write` and `--check` on a
temporary spec folder. `docs/spec/` is stored byte for byte (`-text`), so SHA256SUMS must be
written with LF line endings on every platform."""

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import REPO_ROOT


def _script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    spec = importlib.util.spec_from_file_location(
        "spec_checksums", REPO_ROOT / "scripts" / "spec_checksums.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "SPEC_DIR", tmp_path)
    monkeypatch.setattr(module, "SUMS_FILE", tmp_path / "SHA256SUMS")
    return module


@pytest.mark.xfail(strict=True, reason="--write uses the platform's line endings")
def test_write_uses_lf_line_endings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = _script(tmp_path, monkeypatch)
    (tmp_path / "a.md").write_bytes(b"one\n")
    (tmp_path / "b.yaml").write_bytes(b"two\n")

    assert script.write() == 0
    data = (tmp_path / "SHA256SUMS").read_bytes()
    assert b"\r" not in data
    assert data.count(b"\n") == 2 and data.endswith(b"b.yaml\n")


def test_check_passes_after_write_and_fails_on_a_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script(tmp_path, monkeypatch)
    (tmp_path / "a.md").write_bytes(b"one\n")
    script.write()

    assert script.check() == 0
    (tmp_path / "a.md").write_bytes(b"changed\n")
    assert script.check() == 1
