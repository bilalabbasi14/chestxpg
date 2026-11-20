"""GREEN through its authors' package (decision 0015). Imported only by
`adapters.load_green_model`, after it has set the offline switches; never at package import.

`green_score.GREEN` does the prompt (`make_prompt`, which keeps the first 300 words of each
report), the chat template, greedy decoding (batches of 8, at most 2048 tokens, float16) and the
output clean-up, as its authors run it, except that the batch size can be set lower: the package
fixes 8, which a 20 GB GPU cannot hold (decision 0015, amendment 2026-11-21). It loads the model
and tokenizer from the local directory. Summary statistics are off: they would download a
sentence encoder. Its progress messages go to stderr, so that stdout holds counts only.
"""

import contextlib
import importlib.metadata
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from chestxpg.evaluation.errors import EvaluationError
from chestxpg.evaluation.protocol import ModelDescription

PACKAGE = "green_score"
AUTHORS_BATCH_SIZE = 8  # green_score.GREEN's own batch size
_ANALYSIS = "green_analysis"  # the result column of GREEN's raw (cleaned) outputs


class GreenPackageModel:
    def __init__(self, model_dir: Path, *, batch_size: int = AUTHORS_BATCH_SIZE) -> None:
        if batch_size < 1:
            raise EvaluationError("green: the batch size must be at least 1")
        import green_score
        import torch

        if torch.cuda.device_count() > 1:
            raise EvaluationError(
                "green: more than one GPU is visible; set CUDA_VISIBLE_DEVICES to one GPU "
                "(GREEN's class would start distributed inference, which needs a launcher)"
            )
        cpu = not torch.cuda.is_available()
        with contextlib.redirect_stdout(sys.stderr):
            self._green = green_score.GREEN(
                model_name=str(model_dir), cpu=cpu, compute_summary_stats=False
            )
        # The package reads it when it batches the pairs; its outputs can depend on it
        # (float16, left padding), so the value is recorded with the evaluator.
        self._green.batch_size = batch_size
        self.description = ModelDescription(
            simulated=False,
            implementation=(
                f"{PACKAGE} {_version(PACKAGE)}; torch {torch.__version__}; "
                f"transformers {_version('transformers')}; batch size {batch_size}"
            ),
            device="cpu" if cpu else "cuda",
        )

    def judge(self, pairs: Sequence[tuple[str, str]]) -> list[str]:
        if not pairs:
            return []
        references = [reference for reference, _ in pairs]
        candidates = [candidate for _, candidate in pairs]
        with contextlib.redirect_stdout(sys.stderr):
            result = self._green(references, candidates)
        outputs = list(result[4][_ANALYSIS])
        if len(outputs) != len(pairs):
            raise EvaluationError(
                f"green: the package returned {len(outputs)} outputs for {len(pairs)} pairs"
            )
        return [str(output) for output in outputs]


def _version(name: str) -> str:
    """The installed distribution's version, with the commit it was built from if any."""
    try:
        distribution = importlib.metadata.distribution(name)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"
    version = distribution.version
    direct = distribution.read_text("direct_url.json")
    if direct:
        commit = json.loads(direct).get("vcs_info", {}).get("commit_id")
        if commit:
            version += f" @ {commit[:12]}"
    return version
