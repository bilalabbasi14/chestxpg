"""Loading a real model (decision 0016). It needs the `models` extra, installed in its own
environment because it cannot share one with the `evaluators` extra:

    UV_PROJECT_ENVIRONMENT=.venv-models uv sync --extra models

The extra's modules are imported here only, inside `load_engine`, never at package import. A
model with a local `path` loads offline from it; one without downloads its pinned revision
from the hub at run time (never in tests).
"""

import importlib.util
import os
import sys

from chestxpg.models.config import ModelConfig
from chestxpg.models.engine import Engine
from chestxpg.models.errors import BackendUnavailable

EXTRA = "models"
REQUIRED = ("torch", "transformers", "accelerate", "PIL")
_OFFLINE = ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE")


def _available(module: str) -> bool:
    return module in sys.modules or importlib.util.find_spec(module) is not None


def load_engine(model: ModelConfig) -> Engine:
    missing = [m for m in REQUIRED if not _available(m)]
    if missing:
        raise BackendUnavailable(
            f"{model.model_id}: loading the model needs the optional dependencies, missing "
            f"{', '.join(missing)}: install them in the models environment with "
            f"`uv sync --extra {EXTRA}`"
        )
    if model.path is not None:  # a local copy: never reach the hub
        for variable in _OFFLINE:
            os.environ[variable] = "1"
    from chestxpg.models._hf import TransformersEngine

    return TransformersEngine(model)
