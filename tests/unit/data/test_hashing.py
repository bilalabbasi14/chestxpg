"""Study-ID hashing (spec v0.7 §8.3; decision 0014): the repository's convention, a SHA-256 hex
digest of the ID's UTF-8 bytes, which the tracer accepts."""

import hashlib
from pathlib import Path

import pytest

from chestxpg.tracing.writers import STUDY_HASH

hashing = pytest.importorskip("chestxpg.data.hashing")

pytestmark = pytest.mark.integrity


def test_study_hash_is_the_sha256_hex_digest_of_the_id() -> None:
    assert hashing.study_hash("70000001") == hashlib.sha256(b"70000001").hexdigest()


def test_study_hash_is_deterministic() -> None:
    assert hashing.study_hash("70000001") == hashing.study_hash("70000001")


def test_different_ids_have_different_hashes() -> None:
    assert hashing.study_hash("70000001") != hashing.study_hash("70000002")


def test_the_tracer_accepts_the_hash() -> None:
    assert STUDY_HASH.fullmatch(hashing.study_hash("70000001"))


def test_file_sha256_is_over_the_raw_bytes(tmp_path: Path) -> None:
    path = tmp_path / "a.bin"
    path.write_bytes(b"one\r\ntwo\n")

    assert hashing.file_sha256(path) == hashlib.sha256(b"one\r\ntwo\n").hexdigest()
