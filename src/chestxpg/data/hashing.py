"""Study-ID and file hashes (spec v0.7 §8.3, §12.4; decisions 0011, 0014).

`study_hash` is the repository's convention: the SHA-256 hex digest of the ID's UTF-8 bytes,
as in the demo run, in the form the tracer requires. It has no salt (decision 0014).
"""

import hashlib
from pathlib import Path

_CHUNK = 1 << 20


def study_hash(study_id: str) -> str:
    return hashlib.sha256(study_id.encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    """SHA-256 hex digest of the file's raw bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
