"""The RadGraph adapter's input and archive handling (decision 0015, amendment 2026-11-24),
without the radgraph package: the original inference input (no dataset key), the transformer
pointed at a local copy, and the release archive's layout."""

import io
import json
import tarfile
from pathlib import Path

import pytest

from chestxpg.evaluation import EvaluationError
from chestxpg.evaluation._radgraph_package import extract, original_input, point_at_transformer

HUB_NAME = "microsoft/BiomedNLP-PubMedBERT-base-uncased-abstract-fulltext"
CONFIG = {
    "dataset_reader": {"token_indexers": {"bert": {"model_name": HUB_NAME, "max_length": 512}}},
    "model": {"embedder": {"token_embedders": {"bert": {"model_name": HUB_NAME}}}},
}


def test_the_input_is_the_original_form_without_a_dataset_key() -> None:
    docs = original_input(["No pneumothorax.", "Mild cardiomegaly, stable."])
    assert docs == [
        {"doc_key": "0", "sentences": [["No", "pneumothorax", "."]]},
        {"doc_key": "1", "sentences": [["Mild", "cardiomegaly", ",", "stable", "."]]},
    ]
    assert all("dataset" not in doc for doc in docs)


def test_punctuation_is_split_as_the_original_inference_splits_it() -> None:
    # the original class "[/,-,:,.,!?()]" holds the range ",-," (a comma only): no hyphen split
    (doc,) = original_input(["Left-sided effusion (small)/trace: no change!"])
    expected = ["Left-sided", "effusion", "(", "small", ")", "/", "trace", ":", "no", "change", "!"]
    assert doc["sentences"] == [expected]


def test_an_empty_text_becomes_none_as_in_the_package() -> None:
    assert original_input([""]) == [{"doc_key": "0", "sentences": [["None"]]}]


def test_the_transformer_is_pointed_at_the_local_copy(tmp_path: Path) -> None:
    out = point_at_transformer(CONFIG, tmp_path)
    assert out["dataset_reader"]["token_indexers"]["bert"]["model_name"] == str(tmp_path)
    assert out["model"]["embedder"]["token_embedders"]["bert"]["model_name"] == str(tmp_path)
    assert out["dataset_reader"]["token_indexers"]["bert"]["max_length"] == 512
    assert CONFIG["model"]["embedder"]["token_embedders"]["bert"]["model_name"] == HUB_NAME


def test_a_config_without_the_transformer_fields_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EvaluationError, match="transformer fields"):
        point_at_transformer({"model": {}}, tmp_path)


def _archive(path: Path, names: dict[str, bytes]) -> Path:
    with tarfile.open(path, "w:gz") as tar:
        for name, data in names.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


def test_the_release_archive_is_extracted_where_the_package_looks(tmp_path: Path) -> None:
    archive = _archive(
        tmp_path / "model.tar.gz",
        {
            "config.json": json.dumps(CONFIG).encode(),
            "weights.th": b"synthetic",
            "vocabulary/None__ner_labels.txt": b"OBS-DP\n",
        },
    )
    model_dir = extract(archive, tmp_path / "work")
    assert model_dir == tmp_path / "work" / "radgraph"
    assert (model_dir / "weights.th").read_bytes() == b"synthetic"
    assert (model_dir / "vocabulary" / "None__ner_labels.txt").is_file()


def test_an_archive_without_the_release_files_is_refused(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "model.tar.gz", {"config.json": b"{}"})
    with pytest.raises(EvaluationError, match=r"weights\.th, vocabulary"):
        extract(archive, tmp_path / "work")


def test_a_file_that_is_not_an_archive_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "model.tar.gz"
    bad.write_bytes(b"not a tar")
    with pytest.raises(EvaluationError, match="cannot be extracted"):
        extract(bad, tmp_path / "work")
