"""RadGraph through the `radgraph` package's model code, with the original PhysioNet release
(decision 0015, amendment 2026-11-24). Imported only by `adapters.load_radgraph_model`, after it
has set the offline switches; never at package import.

The PhysioNet `model.tar.gz` holds `config.json`, `weights.th` and `vocabulary/`, the layout the
package loads strictly into its DyGIE++ reimplementation. Two things differ from the package's
own `RadGraph.forward`, so this module builds the input and runs the model itself:

- **No dataset key.** The package tags every report with `"dataset": "radgraph"`, so the model
  looks up the label namespaces `radgraph__ner_labels` and `radgraph__relation_labels`. The
  original checkpoint was trained without a dataset key: its namespaces are `None__...`. The
  input here is the original `inference.py` form, `doc_key` and `sentences` only.
- **Local transformer.** `config.json` names the hub model PubMedBERT; the extracted copy's two
  `model_name` fields are pointed at the local copy given, so nothing is looked up by name.

The archive is extracted to a temporary directory that is removed once the weights are loaded.
Empty texts become "None", as the package does. Progress messages go to stderr.
"""

import contextlib
import importlib.metadata
import json
import re
import sys
import tarfile
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from chestxpg.evaluation.errors import EvaluationError
from chestxpg.evaluation.protocol import ModelDescription

PACKAGE = "radgraph"
MODEL_TYPE = "radgraph"
ARCHIVE_FILES = ("config.json", "weights.th", "vocabulary")
# The original inference.py tokenisation (PhysioNet radgraph/1.0.0 `models/inference.py`; also
# the package's for model type "radgraph"): a space on each side of these punctuation marks.
_PUNCTUATION = re.compile(r"(?<! )(?=[/,-,:,.,!?()])|(?<=[/,-,:,.,!?()])(?! )")


def original_input(texts: Sequence[str]) -> list[dict[str, Any]]:
    """The reports in the original inference.py form: one document per text, keyed by its
    position, one sentence of whitespace tokens, and no dataset key."""
    return [
        {"doc_key": str(n), "sentences": [_PUNCTUATION.sub(" ", text or "None").split()]}
        for n, text in enumerate(texts)
    ]


def point_at_transformer(config: Mapping[str, Any], bert_dir: Path) -> dict[str, Any]:
    """`config` with its tokenizer's and embedder's transformer set to the local copy."""
    out: dict[str, Any] = json.loads(json.dumps(config))
    try:
        out["dataset_reader"]["token_indexers"]["bert"]["model_name"] = str(bert_dir)
        out["model"]["embedder"]["token_embedders"]["bert"]["model_name"] = str(bert_dir)
    except (KeyError, TypeError):
        raise EvaluationError(
            "radgraph: config.json does not have the original release's transformer fields"
        ) from None
    return out


def extract(archive: Path, folder: Path) -> Path:
    """The archive's model directory under `folder/radgraph`, as the package expects it.
    Raises `EvaluationError` for an archive without the release's files."""
    model_dir = folder / MODEL_TYPE
    model_dir.mkdir(parents=True)
    try:
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(model_dir, filter="data")
    except (tarfile.TarError, OSError):
        raise EvaluationError("radgraph: the checkpoint archive cannot be extracted") from None
    missing = [name for name in ARCHIVE_FILES if not (model_dir / name).exists()]
    if missing:
        raise EvaluationError(f"radgraph: the checkpoint archive has no {', '.join(missing)}")
    return model_dir


class RadGraphPackageModel:
    def __init__(self, archive: Path, bert_dir: Path) -> None:
        import radgraph
        import torch

        cuda = torch.cuda.is_available()
        with tempfile.TemporaryDirectory(prefix="chestxpg-radgraph-") as folder:
            model_dir = extract(archive, Path(folder))
            config_path = model_dir / "config.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config_path.write_text(json.dumps(point_at_transformer(config, bert_dir)))
            with contextlib.redirect_stdout(sys.stderr):
                self._radgraph = radgraph.RadGraph(
                    model_type=MODEL_TYPE, model_cache_dir=folder, cuda=0 if cuda else -1
                )
        self.description = ModelDescription(
            simulated=False,
            implementation=(
                f"{PACKAGE} {_version(PACKAGE)} model code, original inference input; "
                f"torch {torch.__version__}; transformers {_version('transformers')}"
            ),
            device="cuda" if cuda else "cpu",
        )

    def annotate(self, texts: Sequence[str]) -> list[dict[str, Any]]:
        if not texts:
            return []
        from radgraph.radgraph import AllennlpDataset, PyTorchDataLoader, batch_to_device
        from radgraph.utils import postprocess_reports

        rg = self._radgraph
        data = AllennlpDataset([rg.reader.text_to_instance(doc) for doc in original_input(texts)])
        data.index_with(rg.model.vocab)
        results = []
        with contextlib.redirect_stdout(sys.stderr):
            for batch in PyTorchDataLoader(batch_size=1, dataset=data):
                output = rg.model(**batch_to_device(batch, rg.device))
                results.append(rg.model.make_output_human_readable(output).to_json())
            annotations = postprocess_reports(results)
        if len(annotations) != len(texts):
            raise EvaluationError(
                f"radgraph: {len(annotations)} annotations for {len(texts)} texts"
            )
        return [annotations[str(n)] for n in range(len(texts))]


def _version(package: str) -> str:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"
