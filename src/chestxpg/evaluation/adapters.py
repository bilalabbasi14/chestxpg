"""Model adapters: load an evaluator's model from a local path given at run time (decision 0015).

None loads anything yet. CheXbert, RadGraph and GREEN need model dependencies (PyTorch,
`transformers` and, for RadGraph, its own inference code) that this repository does not
declare. They are to come as an optional extra once approved (decision 0015, open question
1). Until then each adapter raises `AdapterUnavailable`. Callers check the checkpoint against
its pin first (`checkpoints.verify_checkpoint`), so a wrong file is refused before any load.
"""

from pathlib import Path

from chestxpg.evaluation.chexbert import CheXbertModel
from chestxpg.evaluation.errors import AdapterUnavailable
from chestxpg.evaluation.green import GreenModel
from chestxpg.evaluation.radgraph import RadGraphModel

_NOT_YET = "needs the optional model dependencies, which are not approved yet (decision 0015)"


def load_chexbert_model(path: Path) -> CheXbertModel:
    raise AdapterUnavailable(f"chexbert: loading the model {_NOT_YET}")


def load_radgraph_model(path: Path) -> RadGraphModel:
    raise AdapterUnavailable(f"radgraph: loading the model {_NOT_YET}")


def load_green_model(path: Path) -> GreenModel:
    raise AdapterUnavailable(f"green: loading the model {_NOT_YET}")
