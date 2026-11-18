"""The end-to-end launcher (scripts/serve_e2e.py): a demo run in a temporary runs directory,
served with the built frontend on localhost, the directory removed afterwards."""

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data import TEST_HASH_KEY
from chestxpg.tracing import BACKEND_KIND, load_run
from tests.conftest import REPO_ROOT


def _launcher() -> Any:
    spec = importlib.util.spec_from_file_location(
        "serve_e2e", REPO_ROOT / "scripts" / "serve_e2e.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class RecordingServe:
    """Instead of serving: check what would be served while the runs directory exists."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, dict[str, Any]]] = []
        self.runs: list[Path] = []

    def __call__(self, app: Any, **kwargs: Any) -> None:
        self.calls.append((app, kwargs))
        runs_dir: Path = app.state.settings.runs_dir
        (run,) = [p for p in runs_dir.iterdir() if p.is_dir()]
        assert load_run(run).manifest.config[BACKEND_KIND] == "scripted"
        self.runs.append(runs_dir)


@pytest.mark.integrity
def test_serves_a_simulated_demo_run_with_the_frontend_on_localhost(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_bytes(b"<!doctype html>\n")
    serve = RecordingServe()

    assert _launcher().main(["--dist", str(dist), "--port", "8123"], serve=serve) == 0
    ((app, kwargs),) = serve.calls
    assert kwargs == {"host": "127.0.0.1", "port": 8123}
    assert app.state.settings.frontend_dir == dist
    assert app.state.settings.code_version == "e2e"
    assert app.state.settings.graphs_dir == REPO_ROOT / "graphs"  # any working directory
    assert app.state.settings.vocabulary_path.is_file()
    assert app.state.settings.template_manifest_path.is_file()
    assert not serve.runs[0].exists()  # the temporary runs directory is gone


def test_the_seed_validates_when_started_outside_the_repository_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Playwright starts the launcher in webapp/: every repository path it gives the API,
    the classifier table included, must not depend on the working directory."""
    from fastapi.testclient import TestClient

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_bytes(b"<!doctype html>\n")
    statuses: list[int] = []

    def serve(app: Any, **kwargs: Any) -> None:
        with TestClient(app) as client:
            statuses.append(client.get("/api/v1/graphs/seed-v0-draft/validation").status_code)

    monkeypatch.chdir(tmp_path)
    assert _launcher().main(["--dist", str(dist)], serve=serve) == 0

    assert statuses == [200]


def test_refuses_a_missing_build(tmp_path: Path) -> None:
    serve = RecordingServe()

    assert _launcher().main(["--dist", str(tmp_path / "nothing")], serve=serve) == 2
    assert serve.calls == []


def test_removes_only_its_own_stale_leftovers(tmp_path: Path) -> None:
    import os
    import time

    launcher = _launcher()
    old, recent, other = (
        tmp_path / f"{launcher.PREFIX}old",
        tmp_path / f"{launcher.PREFIX}new",
        tmp_path / "keep-old",
    )
    for folder in (old, recent, other):
        folder.mkdir()
    hours_ago = time.time() - 2 * 3600
    os.utime(old, (hours_ago, hours_ago))
    os.utime(other, (hours_ago, hours_ago))

    assert launcher.remove_stale(tmp_path) == [old]
    assert not old.exists() and recent.exists() and other.exists()


def test_the_e2e_test_recomputes_demo_hashes_with_the_documented_test_key() -> None:
    spec = (REPO_ROOT / "webapp" / "e2e" / "smoke.spec.ts").read_text(encoding="utf-8")

    assert TEST_HASH_KEY.decode() in spec
