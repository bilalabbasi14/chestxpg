"""Inverse map (spec §7.2) and vocabulary hash over raw file bytes (decision 0003)."""

import hashlib
from pathlib import Path

import pytest
import yaml

from chestxpg.vocab import Vocabulary, VocabularyError, load_vocabulary
from tests.unit.vocab.conftest import VALID_MINIMAL

# ---------------------------------------------------------------------------
# inverse map
# ---------------------------------------------------------------------------


def test_inverse_map_from_file(vocab: Vocabulary) -> None:
    assert vocab.inverse_map("chexbert") == {
        "Label A": ["ALPHA", "EPSILON"],
        "Label B": ["BETA"],
        "Label C": ["GAMMA"],
        "Label D": ["DELTA"],
        "Label E": [],
    }


def test_inverse_map_is_a_copy(vocab: Vocabulary) -> None:
    vocab.inverse_map("chexbert")["Label A"].append("BETA")

    assert vocab.inverse_map("chexbert")["Label A"] == ["ALPHA", "EPSILON"]


@pytest.mark.parametrize("evaluator", ["other_evaluator", "nope"])
def test_inverse_map_unknown_or_without_map_raises_key_error(
    vocab: Vocabulary, evaluator: str
) -> None:
    with pytest.raises(KeyError):
        vocab.inverse_map(evaluator)


# ---------------------------------------------------------------------------
# hash
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_hash_is_sha256_of_raw_file_bytes(vocab: Vocabulary) -> None:
    assert vocab.sha256 == hashlib.sha256(VALID_MINIMAL.read_bytes()).hexdigest()


@pytest.mark.integrity
def test_same_bytes_same_hash(tmp_path: Path) -> None:
    copy = tmp_path / "copy.yaml"
    copy.write_bytes(VALID_MINIMAL.read_bytes())

    assert load_vocabulary(copy).sha256 == load_vocabulary(VALID_MINIMAL).sha256


@pytest.mark.integrity
def test_one_byte_change_changes_hash(tmp_path: Path) -> None:
    data = bytearray(VALID_MINIMAL.read_bytes())
    index = data.index(b"valid.")  # in the header comment: parsed data is unchanged
    data[index] = ord("V")
    changed = tmp_path / "changed.yaml"
    changed.write_bytes(bytes(data))

    original = load_vocabulary(VALID_MINIMAL)
    edited = load_vocabulary(changed)

    assert edited.region_ids() == original.region_ids()
    assert edited.sha256 != original.sha256


def test_hash_without_source_bytes_raises() -> None:
    data = yaml.safe_load(VALID_MINIMAL.read_text(encoding="utf-8"))

    with pytest.raises(VocabularyError):
        _ = Vocabulary(data).sha256
