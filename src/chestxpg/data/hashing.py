"""Study-ID and file hashes (spec v0.7 §8.3, §12.4; decisions 0011, 0014).

`study_hash` is HMAC-SHA256 hex with a secret key. Study IDs are short numbers, so a hash without
a key could be reversed by trying them all; with the key kept secret, released logs reveal no IDs.
Real runs read the key with `load_hash_key`; tests and the demo run use `TEST_HASH_KEY`.
"""

import hashlib
import hmac
from collections.abc import Mapping
from pathlib import Path

from chestxpg.data.errors import DataFileError

HASH_KEY_VARIABLE = "CHESTXPG_HASH_KEY"
# A local alternative to the variable, at the repository root; `.gitignore` lists it.
HASH_KEY_FILE = ".chestxpg-hash-key"
# Fixed and public, for tests and the demo run, whose IDs must not vary by machine. Never for real
# data: `load_hash_key` refuses it.
TEST_HASH_KEY = b"chestxpg-test-key-not-secret"

_CHUNK = 1 << 20


def study_hash(study_id: str, key: bytes) -> str:
    """HMAC-SHA256 hex of the ID's UTF-8 bytes. Raises `ValueError` for an empty key."""
    if not key:
        raise ValueError("the study-hash key is empty")
    return hmac.new(key, study_id.encode("utf-8"), hashlib.sha256).hexdigest()


def load_hash_key(environ: Mapping[str, str], key_file: Path) -> bytes:
    """A real run's key: the environment variable, else the key file, without surrounding
    whitespace. Raises `DataFileError` if neither holds a key, or for the public test key."""
    text = environ.get(HASH_KEY_VARIABLE, "").strip()
    if not text and key_file.is_file():
        try:
            # A byte order mark is not part of the key: PowerShell's UTF-8 output starts with one.
            text = key_file.read_text(encoding="utf-8-sig").strip()
        except UnicodeDecodeError:
            raise DataFileError(f"{key_file.name} is not UTF-8 text") from None
    if not text:
        raise DataFileError(f"no study-hash key: set {HASH_KEY_VARIABLE} or create {key_file.name}")
    key = text.encode("utf-8")
    if key == TEST_HASH_KEY:
        raise DataFileError("the study-hash key is the public test key: use a secret key")
    return key


def file_sha256(path: Path) -> str:
    """SHA-256 hex digest of the file's raw bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
