"""Serve the reviewer app for the end-to-end test (decision 0013, design §5.4).

Writes a SIMULATED demo run (scripts/demo_run.py) into a fresh temporary runs directory, then
serves it with the built frontend from one localhost server, until stopped. The temporary
directory is removed on a normal exit; a server killed by Playwright cannot clean up, so
each start also removes this launcher's leftovers older than an hour. Playwright starts it
(webapp/playwright.config.ts):

    uv run python scripts/serve_e2e.py [--port 8799] [--dist webapp/dist]
"""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from chestxpg.webapi.__main__ import main as webapi_main

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PORT = 8799
CODE_VERSION = "e2e"
PREFIX = "chestxpg-e2e-runs-"
STALE_SECONDS = 3600


def remove_stale(tmp: Path, *, now: float | None = None) -> list[Path]:
    """Remove this launcher's temporary runs directories older than an hour (left by killed
    servers); a newer one may belong to a server still running."""
    cutoff = (time.time() if now is None else now) - STALE_SECONDS
    removed = []
    for folder in tmp.glob(f"{PREFIX}*"):
        if folder.is_dir() and folder.stat().st_mtime < cutoff:
            shutil.rmtree(folder, ignore_errors=True)
            removed.append(folder)
    return removed


def _demo_module() -> Any:
    spec = importlib.util.spec_from_file_location("demo_run", ROOT / "scripts" / "demo_run.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module by name
    spec.loader.exec_module(module)
    return module


def main(argv: Sequence[str] | None = None, *, serve: Callable[..., Any] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--dist", type=Path, default=ROOT / "webapp" / "dist")
    args = parser.parse_args(argv)
    remove_stale(Path(tempfile.gettempdir()))
    runs = Path(tempfile.mkdtemp(prefix=PREFIX))
    try:
        _demo_module().run_demo(runs, code_version=CODE_VERSION)
        # repository paths, so the server works from any working directory (Playwright
        # starts it in webapp/)
        command = [
            "--runs",
            str(runs),
            "--graphs",
            str(ROOT / "graphs"),
            "--vocab",
            str(ROOT / "docs" / "spec" / "vocab_v0.3.yaml"),
            "--templates",
            str(ROOT / "graphs" / "templates.txt"),
            "--classifier-table",
            str(ROOT / "config" / "classifier_table.yaml"),
            "--serve-frontend",
            str(args.dist),
            "--port",
            str(args.port),
            "--code-version",
            CODE_VERSION,
        ]
        return webapi_main(command, **({} if serve is None else {"serve": serve}))
    finally:
        shutil.rmtree(runs, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
