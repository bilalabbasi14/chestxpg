"""Shared test paths."""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_DIR = REPO_ROOT / "docs" / "spec"
SPEC_VOCAB_PATH = SPEC_DIR / "vocab_v0.2.yaml"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def spec_vocab_path() -> Path:
    return SPEC_VOCAB_PATH


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR
