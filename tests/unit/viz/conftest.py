"""Shared helpers for viz tests."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType

from chestxpg.graph import Graph, load_graph
from tests.conftest import FIXTURES_DIR

GRAPHS = FIXTURES_DIR / "graphs" / "valid"
GOLDEN_BUILDER = FIXTURES_DIR / "viz" / "build_golden.py"


def golden() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_golden", GOLDEN_BUILDER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def graph(name: str) -> Graph:
    return load_graph(GRAPHS / f"{name}.json")


def mermaid_block(markdown: str) -> str:
    """The body of the first ```mermaid fence."""
    match = re.search(r"```mermaid\n(.*?)\n```", markdown, re.S)
    assert match is not None, "no mermaid block"
    return match.group(1)


def section(markdown: str, title: str) -> str:
    """The text of a `## title` section up to the next `## ` heading."""
    match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", markdown, re.S | re.M)
    assert match is not None, f"no section {title!r}"
    return match.group(1)


def table_rows(text: str) -> list[str]:
    """Markdown table lines of `text` (header and separator included)."""
    return [line for line in text.splitlines() if line.startswith("|")]


def write_graph(path: Path, data: dict[str, object]) -> Path:
    import json

    path.write_text(json.dumps(data), encoding="utf-8")
    return path
