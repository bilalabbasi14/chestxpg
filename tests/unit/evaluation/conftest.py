"""Shared helpers for the evaluation unit tests: the evaluation fixture vocabulary (synthetic
labels "Label A" to "Label G"), label sets built from letters, and study hashes."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.evaluation import LabelTables, LabelValue
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR

EVALUATION_VOCAB = FIXTURES_DIR / "vocab" / "evaluation.yaml"
LETTERS = "ABCDEFG"


def label(letter: str) -> str:
    return f"Label {letter}"


def labels(**values: str) -> dict[str, LabelValue]:
    """A full label set: every fixture label blank except the letters given,
    e.g. `labels(A="positive", C="uncertain")`."""
    unknown = set(values) - set(LETTERS)
    assert not unknown, unknown
    return {label(x): LabelValue(values.get(x, "blank")) for x in LETTERS}


def study(n: int) -> str:
    """A study hash in the tracer's form (64 lowercase hex digits)."""
    return f"{n:064x}"


def vocabulary_data() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(EVALUATION_VOCAB.read_text(encoding="utf-8"))
    return data


def vocabulary_with(chexbert: Mapping[str, Any] | None = None, **blocks: Any) -> Vocabulary:
    """The fixture vocabulary with keys of its `chexbert` block replaced (a value None removes
    the key), and other evaluator blocks replaced whole."""
    data = vocabulary_data()
    block = data["evaluator_mappings"]["chexbert"]
    for key, value in (chexbert or {}).items():
        if value is None:
            block.pop(key, None)
        else:
            block[key] = value
    for name, value in blocks.items():
        if value is None:
            data["evaluator_mappings"].pop(name, None)
        else:
            data["evaluator_mappings"][name] = value
    return Vocabulary(data)


@pytest.fixture(scope="session")
def vocab() -> Vocabulary:
    return load_vocabulary(EVALUATION_VOCAB)


@pytest.fixture(scope="session")
def tables(vocab: Vocabulary) -> LabelTables:
    return LabelTables.from_vocabulary(vocab)


@pytest.fixture
def tmp_file(tmp_path: Path) -> Path:
    path = tmp_path / "checkpoint.bin"
    path.write_bytes(b"synthetic checkpoint bytes")
    return path
