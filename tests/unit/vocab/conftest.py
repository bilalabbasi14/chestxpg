"""Fixture vocabularies for the vocab unit tests."""

from pathlib import Path

import pytest

from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR

VOCAB_FIXTURES = FIXTURES_DIR / "vocab"
VALID_MINIMAL = VOCAB_FIXTURES / "valid_minimal.yaml"


def invalid_fixture(code: str) -> Path:
    return VOCAB_FIXTURES / f"invalid_{code}.yaml"


@pytest.fixture
def vocab() -> Vocabulary:
    return load_vocabulary(VALID_MINIMAL)
