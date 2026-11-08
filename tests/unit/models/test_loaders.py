"""The model loaders and the boundaries of the `models` extra (decision 0016). The extra lives in
its own environment, apart from the `evaluators` extra: model-backend code never imports the
evaluation adapters, nor the reverse, and nothing imports torch, transformers or Pillow until a
real model is loaded."""

import ast
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

import chestxpg.evaluation
import chestxpg.models
from chestxpg.models import BackendUnavailable, ModelConfig, load_engine

EXTRA_MODULES = ("torch", "transformers", "accelerate", "PIL")


def _imports(package: Path, *, module_level: bool = False) -> dict[Path, set[str]]:
    """Every module a file imports, or only those imported at module level."""
    found: dict[Path, set[str]] = {}
    for path in sorted(package.rglob("*.py")):
        names: set[str] = set()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        nodes = tree.body if module_level else list(ast.walk(tree))
        for node in nodes:
            if isinstance(node, ast.Import):
                names.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module)
        found[path] = names
    return found


MODELS = Path(chestxpg.models.__file__).parent
EVALUATION = Path(chestxpg.evaluation.__file__).parent


@pytest.mark.integrity
def test_model_backend_code_never_imports_the_evaluation_module() -> None:
    for path, names in _imports(MODELS).items():
        assert not [n for n in names if n.startswith("chestxpg.evaluation")], path


@pytest.mark.integrity
def test_evaluation_code_never_imports_the_model_backends() -> None:
    for path, names in _imports(EVALUATION).items():
        assert not [n for n in names if n.startswith("chestxpg.models")], path


def test_only_the_engine_module_imports_the_extra_at_module_level() -> None:
    """Elsewhere an import of the extra sits inside the function that needs it (Pillow in
    `ImageStore.load`)."""
    for path, names in _imports(MODELS, module_level=True).items():
        if path.name == "_hf.py":
            continue
        assert not [n for n in names if n.split(".")[0] in EXTRA_MODULES], path


def test_importing_the_package_loads_none_of_the_extra() -> None:
    code = (
        "import sys, chestxpg.models, chestxpg.arms; "
        f"print(sorted(m for m in {EXTRA_MODULES!r} if m in sys.modules))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)

    assert out.stdout.strip() == "[]"


def _installed() -> bool:
    return all(importlib.util.find_spec(m) is not None for m in ("torch", "transformers", "PIL"))


@pytest.mark.skipif(_installed(), reason="the models extra is installed")
def test_without_the_extra_loading_says_how_to_install_it() -> None:
    config = ModelConfig.from_mapping(
        {"family": "qwen2.5-vl", "model_id": "Qwen/Qwen2.5-VL-7B-Instruct", "revision": "d" * 40}
    )

    with pytest.raises(BackendUnavailable, match="--extra models"):
        load_engine(config)
