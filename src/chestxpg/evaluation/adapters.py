"""Model adapters: load an evaluator's model from local paths given at run time (decision 0015).

The real models need the optional `evaluators` extra (`uv sync --extra evaluators`: PyTorch,
transformers and GREEN's own package, pinned in pyproject.toml); CI never installs it. Their
modules are imported here only, inside the loaders, after the Hugging Face libraries are set
offline: nothing is ever downloaded. Without the extra a loader raises `AdapterUnavailable`
saying how to install it. Callers check each path against its pin first
(`checkpoints.verify_checkpoint`), so a wrong file is refused before any load.

RadGraph runs through the `radgraph` package's model code on the original PhysioNet release,
with the original inference input (decision 0015, amendment 2026-11-24).
"""

import importlib.util
import os
import sys
from pathlib import Path

from chestxpg.evaluation.chexbert import CheXbertHeads, CheXbertModel
from chestxpg.evaluation.errors import AdapterUnavailable, EvaluationError
from chestxpg.evaluation.green import GreenModel
from chestxpg.evaluation.radgraph import RadGraphModel

EXTRA = "evaluators"
_OFFLINE = ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE")


def _available(module: str) -> bool:
    return module in sys.modules or importlib.util.find_spec(module) is not None


def _require(evaluator: str, *modules: str) -> None:
    missing = [m for m in modules if not _available(m)]
    if missing:
        raise AdapterUnavailable(
            f"{evaluator}: the model needs the optional dependencies, missing "
            f"{', '.join(missing)}: install them with `uv sync --extra {EXTRA}`"
        )
    for variable in _OFFLINE:  # read when the libraries are imported, so set before
        os.environ[variable] = "1"


def load_chexbert_model(checkpoint: Path, *, bert_dir: Path, heads: CheXbertHeads) -> CheXbertModel:
    """CheXbert from `chexbert.pth` and a local copy of bert-base-uncased (its configuration
    and tokenizer, which the checkpoint does not hold)."""
    _require("chexbert", "torch", "transformers")
    from chestxpg.evaluation._chexbert_torch import TorchCheXbertModel

    return TorchCheXbertModel(checkpoint, bert_dir, heads)


GREEN_AUTHORS_BATCH_SIZE = 8  # the batch size GREEN's own package uses


def load_green_model(model_dir: Path, *, batch_size: int = GREEN_AUTHORS_BATCH_SIZE) -> GreenModel:
    """GREEN from a local copy of its model directory, run by GREEN's own package, judging
    `batch_size` pairs at a time (its authors' 8 unless set lower to fit the GPU; decision 0015,
    amendment 2026-11-21). Raises `EvaluationError` for a batch size below 1."""
    if batch_size < 1:
        raise EvaluationError("green: the batch size must be at least 1")
    _require("green", "torch", "green_score")
    from chestxpg.evaluation._green_package import GreenPackageModel

    return GreenPackageModel(model_dir, batch_size=batch_size)


def load_radgraph_model(checkpoint: Path, *, bert_dir: Path) -> RadGraphModel:
    """RadGraph from the PhysioNet release's `model.tar.gz` and a local copy of PubMedBERT,
    the transformer its configuration names."""
    _require("radgraph", "torch", "transformers", "radgraph")
    from chestxpg.evaluation._radgraph_package import RadGraphPackageModel

    return RadGraphPackageModel(checkpoint, bert_dir)
