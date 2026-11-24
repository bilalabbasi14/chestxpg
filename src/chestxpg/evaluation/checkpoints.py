"""Checkpoint sources and pins (spec v0.7 §12.1, §12.4; decision 0015).

A pin is a source, a revision and a SHA-256 given at run time. The local checkpoint is checked
against the pin before a model would load it. A directory checkpoint (a model of several files)
is hashed over its files: SHA-256 of the sorted lines "<relative POSIX path>\\0<file SHA-256>\\n".
"""

import hashlib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.data.hashing import file_sha256
from chestxpg.evaluation.errors import EvaluationError

SHA256_PATTERN = r"^[0-9a-f]{64}$"


class _CheckpointModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CheckpointSource(_CheckpointModel):
    """Where a checkpoint comes from: `repository` on `host`, and the file in it (`path`), or
    None when the checkpoint is the repository's whole model directory."""

    name: str  # the evaluator
    host: str
    repository: str
    path: str | None
    licence: str


class CheckpointPin(_CheckpointModel):
    source: CheckpointSource
    revision: str = Field(min_length=1)
    sha256: str = Field(pattern=SHA256_PATTERN)


# The sources named for M1 (spec §12.1 asks for access and licences to be confirmed at M1).
CHEXBERT_SOURCE = CheckpointSource(
    name="chexbert",
    host="huggingface",
    repository="StanfordAIMI/RRG_scorers",
    path="chexbert.pth",
    licence="MIT",
)
# CheXbert's tokenizer and BERT configuration: its checkpoint holds the weights only.
BERT_BASE_UNCASED_SOURCE = CheckpointSource(
    name="chexbert-bert",
    host="huggingface",
    repository="google-bert/bert-base-uncased",
    path=None,
    licence="Apache-2.0",
)
# The original release only, local only (S03 §4.4; spec §12.1, §13 item 3; researcher decision
# 2026-11-07). The archive holds config.json, weights.th and vocabulary/ (decision 0015,
# amendment 2026-11-24); the folder's loose vocabulary copy is not used.
RADGRAPH_SOURCE = CheckpointSource(
    name="radgraph",
    host="physionet",
    repository="radgraph/1.0.0",
    path="models/model_checkpoint/model.tar.gz",
    licence="PhysioNet Credentialed Health Data License 1.5.0",
)
# The transformer RadGraph's config.json names (renamed BiomedBERT on the hub since).
PUBMEDBERT_SOURCE = CheckpointSource(
    name="radgraph-bert",
    host="huggingface",
    repository="microsoft/BiomedNLP-PubMedBERT-base-uncased-abstract-fulltext",
    path=None,
    licence="MIT",
)
GREEN_SOURCE = CheckpointSource(
    name="green",
    host="huggingface",
    repository="StanfordAIMI/GREEN-RadLlama2-7b",
    path=None,
    licence="Llama 2 Community License",
)


def checkpoint_sha256(path: Path) -> str:
    """SHA-256 of a checkpoint file's bytes, or of a checkpoint directory's files. Raises
    `EvaluationError` for a missing path or a directory without files."""
    if path.is_file():
        return file_sha256(path)
    if not path.is_dir():
        raise EvaluationError("checkpoint not found")
    lines = sorted(
        f"{file.relative_to(path).as_posix()}\0{file_sha256(file)}\n"
        for file in path.rglob("*")
        if file.is_file()
    )
    if not lines:
        raise EvaluationError("checkpoint directory has no files")
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def verify_checkpoint(path: Path, pin: CheckpointPin) -> None:
    """Raise `EvaluationError`, naming the source only, unless the checkpoint at `path` has the
    pinned SHA-256."""
    try:
        actual = checkpoint_sha256(path)
    except EvaluationError as error:
        raise EvaluationError(f"{pin.source.name} {error}") from None
    if actual != pin.sha256:
        raise EvaluationError(f"{pin.source.name} checkpoint: SHA-256 does not match the pin")
