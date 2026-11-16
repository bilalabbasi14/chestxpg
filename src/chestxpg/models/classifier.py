"""The second-read classifier (decision 0019; spec v0.7 §9.1, §9.2, §12.1, §20 #39): a
TorchXRayVision DenseNet on the full image, giving one probability per label it was trained
for. The label -> concept table and its thresholds are applied outside, by SECOND_READ.

The weights file is a pickled model that the library loads with `weights_only=False`, so
loading it runs code from the file. It is therefore pinned by name, file name and SHA-256, and
checked before the library is imported or touches it. The library is then pointed at the
folder that holds the checked file, so it finds the file and never downloads one.

The library rescales each output so that its own operating threshold maps to 0.5. An output it
was not trained for (an empty label, or no operating threshold) stays at a constant 0.5, which
a 0.5 threshold would read as present, so only the labels with a threshold are returned.
"""

import hashlib
import importlib
import math
import os
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Protocol

from chestxpg.backends.types import (
    CallMeta,
    ClassifierRequest,
    ClassifierResponse,
    DecodingParams,
)
from chestxpg.models.config import LIBRARY, ClassifierConfig
from chestxpg.models.errors import BackendUnavailable, ModelConfigError

__all__ = [
    "ClassifierConfig",
    "ClassifierModel",
    "XrvClassifier",
    "XrvModel",
    "check_weights_file",
    "load_xrv",
    "supported_labels",
]

_CHUNK = 1 << 20


class ClassifierModel(Protocol):
    """A loaded classifier: the labels it gives, and their probabilities for one image."""

    @property
    def labels(self) -> tuple[str, ...]: ...

    def predict(self, image: Any) -> dict[str, float]: ...


def supported_labels(labels: Sequence[str], op_threshs: Sequence[float] | None) -> tuple[str, ...]:
    """The outputs the weights were trained for: a non-empty label, with an operating
    threshold when the weights have thresholds at all."""
    if op_threshs is None:
        return tuple(label for label in labels if label)
    return tuple(
        label
        for label, threshold in zip(labels, op_threshs, strict=True)
        if label and not math.isnan(threshold)
    )


def check_weights_file(config: ClassifierConfig) -> Path:
    """The pinned weights file, after its SHA-256 check. Raises `BackendUnavailable` if it is
    missing or differs; neither message names the folder."""
    path = config.weights_dir / config.weights_file
    if not path.is_file():
        raise BackendUnavailable(
            "classifier: the file named by weights_file is not in weights_dir; download it "
            "once and check its SHA-256 against weights_sha256"
        )
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    if digest.hexdigest() != config.weights_sha256:
        raise BackendUnavailable(
            "classifier: the weights file's SHA-256 is not weights_sha256; it is not loaded, "
            "because loading it runs code from the file"
        )
    return path


def load_xrv(config: ClassifierConfig, *, library: Any = None, torch: Any = None) -> "XrvModel":
    """The pinned DenseNet, loaded only after `check_weights_file`. `library` and `torch` are
    the modules (imported here when not given; tests pass stand-ins)."""
    check_weights_file(config)
    if library is None:
        library = _import(LIBRARY)
    entry = library.models.model_urls.get(config.weights)
    if entry is None:
        raise ModelConfigError(f"classifier: the library has no weights {config.weights!r}")
    if os.path.basename(entry["weights_url"]) != config.weights_file:
        raise ModelConfigError(
            "classifier: weights_file is not the file the library loads for these weights, "
            "so it would download another"
        )
    net = library.models.DenseNet(weights=config.weights, cache_dir=str(config.weights_dir))
    net = net.to(config.device)
    net.eval()
    labels = supported_labels(list(net.pathologies), entry.get("op_threshs"))
    resolution = int(entry.get("input_resolution", 224))
    return XrvModel(net, library, torch, labels, resolution, config.device)


def _import(name: str) -> Any:
    try:
        return importlib.import_module(name)
    except ImportError:
        raise BackendUnavailable(
            f"classifier: {name} is not installed; it is in the models extra"
        ) from None


class XrvModel:
    """The loaded DenseNet with the library's own preprocessing: grey scale, its value
    normalisation, a centre crop and a resize to the weights' resolution."""

    def __init__(
        self,
        net: Any,
        library: Any,
        torch: Any,
        labels: tuple[str, ...],
        resolution: int,
        device: str,
    ) -> None:
        self.net = net
        self.library = library
        self.torch = torch
        self._labels = labels
        self.resolution = resolution
        self.device = device

    @property
    def labels(self) -> tuple[str, ...]:
        return self._labels

    def predict(self, image: Any) -> dict[str, float]:
        import numpy as np  # the `models` extra

        torch = self.torch if self.torch is not None else _import("torch")
        datasets = self.library.datasets
        grey = np.asarray(image.convert("L"), dtype=np.float32)
        pixels = datasets.normalize(grey, 255)[None, ...]
        pixels = datasets.XRayCenterCrop()(pixels)
        pixels = datasets.XRayResizer(self.resolution)(pixels)
        with torch.no_grad():
            batch = torch.from_numpy(pixels)[None, ...].to(self.device)
            out = self.net(batch)[0].cpu().tolist()
        wanted = set(self._labels)
        return {
            label: float(value)
            for label, value in zip(self.net.pathologies, out, strict=True)
            if label in wanted
        }


class XrvClassifier:
    """The `Classifier` backend: the full image through the loaded model, with the pinned
    weights as the call's model and revision."""

    def __init__(
        self,
        model: ClassifierModel,
        load_image: Callable[[str, str | None], Any],
        config: ClassifierConfig,
        *,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.model = model
        self.load_image = load_image
        self.config = config
        self.clock = clock

    @property
    def labels(self) -> tuple[str, ...]:
        return self.model.labels

    def predict(self, request: ClassifierRequest) -> ClassifierResponse:
        image = self.load_image(request.image_ref, None)
        start = self.clock()
        probabilities = self.model.predict(image)
        latency = self.clock() - start
        return ClassifierResponse(
            probabilities=probabilities,
            meta=CallMeta(
                model_id=f"{self.config.library}/{self.config.weights}",
                model_revision=self.config.weights_sha256,
                decoding=DecodingParams(temperature=0),
                tokens_in=0,
                tokens_out=0,
                latency_s=max(latency, 0.0),
            ),
        )
