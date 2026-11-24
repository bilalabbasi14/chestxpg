"""Checkpoint pinning (spec v0.7 §12.1, §12.4 "model revision hashes"; decision 0015): each
evaluator's checkpoint is pinned by its source, a revision and a SHA-256 given at run time, and
the local file is checked against the pin before any model would load it. A directory (a model
of several files) is hashed over its files' relative paths and hashes."""

import hashlib
from pathlib import Path

import pytest
from pydantic import ValidationError

from chestxpg.evaluation import (
    BERT_BASE_UNCASED_SOURCE,
    CHEXBERT_SOURCE,
    GREEN_SOURCE,
    RADGRAPH_SOURCE,
    CheckpointPin,
    EvaluationError,
    checkpoint_sha256,
    verify_checkpoint,
)


def _pin(sha256: str) -> CheckpointPin:
    return CheckpointPin(source=CHEXBERT_SOURCE, revision="0123abc", sha256=sha256)


def test_a_file_is_hashed_over_its_bytes(tmp_file: Path) -> None:
    assert checkpoint_sha256(tmp_file) == hashlib.sha256(tmp_file.read_bytes()).hexdigest()


def _model_dir(root: Path, files: dict[str, bytes]) -> Path:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return root


def test_a_directory_is_hashed_over_its_relative_paths_and_file_hashes(tmp_path: Path) -> None:
    model = _model_dir(tmp_path / "m", {"config.json": b"{}", "shards/1.bin": b"weights"})
    lines = sorted(
        f"{name}\0{hashlib.sha256(content).hexdigest()}\n"
        for name, content in {"config.json": b"{}", "shards/1.bin": b"weights"}.items()
    )

    assert checkpoint_sha256(model) == hashlib.sha256("".join(lines).encode()).hexdigest()


def test_a_directory_hash_does_not_depend_on_the_order_files_were_written(
    tmp_path: Path,
) -> None:
    one = _model_dir(tmp_path / "one", {"a.bin": b"1", "b.bin": b"2"})
    two = _model_dir(tmp_path / "two", {"b.bin": b"2", "a.bin": b"1"})

    assert checkpoint_sha256(one) == checkpoint_sha256(two)


@pytest.mark.parametrize(
    "change", [{"a.bin": b"changed", "b.bin": b"2"}, {"a2.bin": b"1", "b.bin": b"2"}]
)
def test_a_changed_or_renamed_file_changes_the_directory_hash(
    tmp_path: Path, change: dict[str, bytes]
) -> None:
    base = _model_dir(tmp_path / "base", {"a.bin": b"1", "b.bin": b"2"})

    assert checkpoint_sha256(_model_dir(tmp_path / "other", change)) != checkpoint_sha256(base)


def test_an_empty_directory_or_a_missing_path_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()

    with pytest.raises(EvaluationError, match="no files"):
        checkpoint_sha256(tmp_path / "empty")
    with pytest.raises(EvaluationError, match="not found"):
        checkpoint_sha256(tmp_path / "missing")


def test_a_matching_checkpoint_passes(tmp_file: Path) -> None:
    verify_checkpoint(tmp_file, _pin(checkpoint_sha256(tmp_file)))


def test_a_mismatching_checkpoint_is_refused_naming_the_source_only(tmp_file: Path) -> None:
    with pytest.raises(EvaluationError, match="chexbert") as caught:
        verify_checkpoint(tmp_file, _pin("0" * 64))

    assert str(tmp_file) not in str(caught.value)
    assert checkpoint_sha256(tmp_file) not in str(caught.value)


@pytest.mark.parametrize("sha256", ["0" * 63, "A" * 64, "g" * 64, ""])
def test_a_pin_needs_a_lowercase_sha256(sha256: str) -> None:
    with pytest.raises(ValidationError):
        _pin(sha256)


def test_a_pin_needs_a_revision() -> None:
    with pytest.raises(ValidationError):
        CheckpointPin(source=CHEXBERT_SOURCE, revision="", sha256="0" * 64)


def test_the_sources_to_pin_are_recorded() -> None:
    """The sources named for M1; revision and SHA-256 come at run time."""
    assert (CHEXBERT_SOURCE.host, CHEXBERT_SOURCE.repository, CHEXBERT_SOURCE.path) == (
        "huggingface",
        "StanfordAIMI/RRG_scorers",
        "chexbert.pth",
    )
    assert CHEXBERT_SOURCE.licence == "MIT"
    # the original release only (researcher decision 2026-11-07): credentialed, local only
    assert (RADGRAPH_SOURCE.host, RADGRAPH_SOURCE.repository) == ("physionet", "radgraph/1.0.0")
    assert RADGRAPH_SOURCE.path == "models/model_checkpoint/model.tar.gz"
    assert "Credentialed" in RADGRAPH_SOURCE.licence
    # CheXbert's tokenizer and BERT configuration, which its checkpoint does not hold
    assert BERT_BASE_UNCASED_SOURCE.repository == "google-bert/bert-base-uncased"
    assert BERT_BASE_UNCASED_SOURCE.licence == "Apache-2.0"
    assert GREEN_SOURCE.repository == "StanfordAIMI/GREEN-RadLlama2-7b"
    assert GREEN_SOURCE.path is None  # a model directory
