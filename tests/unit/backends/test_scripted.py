"""Scripted backends live in the package without breaking the module order (decision 0002;
decision 0007 amendment)."""

import ast
from pathlib import Path

import chestxpg.backends.scripted as scripted


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
        elif isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
    return names


def test_backends_scripted_imports_nothing_above_backends() -> None:
    imported = _imported_modules(Path(scripted.__file__))

    assert not {m for m in imported if m.startswith(("chestxpg.executor", "chestxpg.tracing"))}
