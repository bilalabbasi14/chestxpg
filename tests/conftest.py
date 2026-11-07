"""Shared test paths."""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_DIR = REPO_ROOT / "docs" / "spec"
SPEC_VOCAB_PATH = SPEC_DIR / "vocab_v0.2.yaml"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--gpu",
        action="store_true",
        help="run the tests marked gpu: real evaluator models (decision 0015)",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Tests marked gpu run only with --gpu: they need the evaluators extra and checkpoints."""
    if config.getoption("--gpu"):
        return
    skip = pytest.mark.skip(reason="real-model test: run pytest with --gpu")
    for item in items:
        if "gpu" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def spec_vocab_path() -> Path:
    return SPEC_VOCAB_PATH


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR
