"""The second-read classifier backend (decision 0019; spec v0.7 §9.1, §9.2, §12.1, §20 #39).

The weights are a pickled model that the library loads with `weights_only=False`, so the file
is checked against its pinned SHA-256 before the library is imported or touches it, and the
library is pointed at the folder that holds it, so it never downloads. Outputs the weights
were not trained for (an empty label, or no operating threshold) are dropped: they come back
as a constant 0.5, which a 0.5 threshold would read as present. No test here needs torch or
the library: a stand-in module and a fake model take their place.
"""

import hashlib
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest

from chestxpg.backends.types import ClassifierRequest
from chestxpg.models import BackendsConfig, BackendUnavailable, ModelConfigError

PENDING = "the classifier backend is not built yet"
WEIGHTS = "densenet121-res224-all"
FILE = "weights-best.pt"
URL = f"https://example.invalid/releases/{FILE}"
CONTENT = b"stand-in weights: never unpickled in tests"
SHA = hashlib.sha256(CONTENT).hexdigest()


def _config(weights_dir: Path, **changes: Any) -> Any:
    from chestxpg.models.classifier import ClassifierConfig

    data = {
        "library": "torchxrayvision",
        "weights": WEIGHTS,
        "weights_file": FILE,
        "weights_dir": str(weights_dir),
        "weights_sha256": SHA,
        "device": "cpu",
    } | changes
    return ClassifierConfig.from_mapping(data)


@pytest.fixture
def weights_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "xrv"
    folder.mkdir()
    (folder / FILE).write_bytes(CONTENT)
    return folder


class _FakeDenseNet:
    made: ClassVar[list[dict[str, Any]]] = []

    def __init__(self, *, weights: str, cache_dir: str) -> None:
        type(self).made.append({"weights": weights, "cache_dir": cache_dir})
        self.pathologies = ["Atelectasis", "", "Cardiomegaly", "Fracture"]

    def to(self, device: str) -> "_FakeDenseNet":
        return self

    def eval(self) -> "_FakeDenseNet":
        return self


def _fake_library(op_threshs: list[float] | None = None) -> Any:
    _FakeDenseNet.made = []
    entry = {
        "weights_url": URL,
        "labels": ["Atelectasis", "", "Cardiomegaly", "Fracture"],
        "op_threshs": op_threshs if op_threshs is not None else [0.1, math.nan, 0.05, math.nan],
        "input_resolution": 224,
    }
    return SimpleNamespace(
        models=SimpleNamespace(model_urls={WEIGHTS: entry}, DenseNet=_FakeDenseNet)
    )


# -- configuration -----------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_the_configuration_pins_name_file_and_hash(weights_dir: Path) -> None:
    config = _config(weights_dir)

    assert (config.weights, config.weights_file, config.weights_sha256) == (WEIGHTS, FILE, SHA)


@pytest.mark.xfail(strict=True, reason=PENDING)
@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"weights_sha256": "abc"}, "weights_sha256"),
        ({"weights_sha256": SHA.upper()}, "weights_sha256"),
        ({"weights": "resnet50-res512-all"}, "weights"),
        ({"library": "another"}, "library"),
        ({"device": "gpu"}, "device"),
        ({"weights_file": "sub/dir.pt"}, "weights_file"),
        ({"extra": 1}, "extra"),
    ],
    ids=[
        "short-hash",
        "upper-case-hash",
        "not-densenet",
        "library",
        "device",
        "file-path",
        "extra",
    ],
)
def test_a_bad_configuration_names_the_field(
    weights_dir: Path, changes: dict[str, Any], field: str
) -> None:
    with pytest.raises(ModelConfigError, match=field):
        _config(weights_dir, **changes)


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_the_description_for_the_manifest_holds_no_path(weights_dir: Path) -> None:
    described = _config(weights_dir).describe()

    assert described == {
        "library": "torchxrayvision",
        "weights": WEIGHTS,
        "weights_file": FILE,
        "weights_sha256": SHA,
        "device": "cpu",
    }
    assert str(weights_dir) not in repr(described)


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_the_backends_configuration_takes_an_optional_classifier(weights_dir: Path) -> None:
    revision = "c" * 40
    base = {
        "vlm": {
            "family": "qwen2.5-vl",
            "model_id": "Qwen/Qwen2.5-VL-7B-Instruct",
            "revision": revision,
        },
        "roles": {"guidance": "vlm", "controller": "vlm", "verifier": "vlm", "final_check": "vlm"},
    }
    classifier = _config(weights_dir).model_dump(mode="json")

    assert BackendsConfig.from_mapping(base).classifier is None
    assert BackendsConfig.from_mapping(base | {"classifier": classifier}).classifier == _config(
        weights_dir
    )


# -- the weights file is checked before anything loads it -------------------------------------


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_a_missing_weights_file_is_refused_before_the_library_is_touched(tmp_path: Path) -> None:
    from chestxpg.models.classifier import load_xrv

    library = _fake_library()
    with pytest.raises(BackendUnavailable, match="weights_file") as error:
        load_xrv(_config(tmp_path), library=library, torch=None)
    assert _FakeDenseNet.made == []
    assert str(tmp_path) not in str(error.value)


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_a_weights_file_with_another_hash_is_refused_before_the_library_is_touched(
    weights_dir: Path,
) -> None:
    from chestxpg.models.classifier import load_xrv

    (weights_dir / FILE).write_bytes(CONTENT + b" changed")
    with pytest.raises(BackendUnavailable, match="SHA-256") as error:
        load_xrv(_config(weights_dir), library=_fake_library(), torch=None)
    assert _FakeDenseNet.made == []
    assert str(weights_dir) not in str(error.value)


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_the_library_is_pointed_at_the_checked_file_so_it_never_downloads(
    weights_dir: Path,
) -> None:
    from chestxpg.models.classifier import load_xrv

    load_xrv(_config(weights_dir), library=_fake_library(), torch=None)

    assert _FakeDenseNet.made == [{"weights": WEIGHTS, "cache_dir": str(weights_dir)}]


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_a_weights_file_the_library_would_not_load_is_refused(weights_dir: Path) -> None:
    """If the pinned file name is not the library's own for these weights, the library would
    look for another file and download it."""
    from chestxpg.models.classifier import load_xrv

    (weights_dir / "other.pt").write_bytes(CONTENT)
    with pytest.raises(ModelConfigError, match="weights_file"):
        load_xrv(_config(weights_dir, weights_file="other.pt"), library=_fake_library(), torch=None)
    assert _FakeDenseNet.made == []


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_weights_the_library_does_not_know_are_refused(weights_dir: Path) -> None:
    from chestxpg.models.classifier import load_xrv

    with pytest.raises(ModelConfigError, match="weights"):
        load_xrv(
            _config(weights_dir, weights="densenet121-res224-none"),
            library=_fake_library(),
            torch=None,
        )


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_only_outputs_the_weights_were_trained_for_are_labels(weights_dir: Path) -> None:
    """The empty label and Fracture (no operating threshold) would always read 0.5."""
    from chestxpg.models.classifier import load_xrv

    model = load_xrv(_config(weights_dir), library=_fake_library(), torch=None)

    assert model.labels == ("Atelectasis", "Cardiomegaly")


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_supported_labels_drop_empty_names_and_missing_thresholds() -> None:
    from chestxpg.models.classifier import supported_labels

    assert supported_labels(["A", "", "B", "C"], [0.1, 0.2, math.nan, 0.3]) == ("A", "C")
    assert supported_labels(["A", "B"], None) == ("A", "B")


# -- the backend -----------------------------------------------------------------------------


class _FakeModel:
    labels = ("Atelectasis", "Cardiomegaly")

    def __init__(self) -> None:
        self.seen: list[Any] = []

    def predict(self, image: Any) -> dict[str, float]:
        self.seen.append(image)
        return {"Atelectasis": 0.25, "Cardiomegaly": 0.75}


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_the_backend_reads_the_full_image_and_records_the_pinned_weights(
    weights_dir: Path,
) -> None:
    from chestxpg.models.classifier import XrvClassifier

    loads: list[tuple[str, str | None]] = []

    def load_image(ref: str, crop: str | None) -> str:
        loads.append((ref, crop))
        return "the image"

    ticks = iter([10.0, 10.5])
    model = _FakeModel()
    classifier = XrvClassifier(model, load_image, _config(weights_dir), clock=lambda: next(ticks))
    response = classifier.predict(ClassifierRequest(call_id="c1", image_ref="ab" * 32))

    assert loads == [("ab" * 32, None)] and model.seen == ["the image"]
    assert response.probabilities == {"Atelectasis": 0.25, "Cardiomegaly": 0.75}
    meta = response.meta
    assert (meta.model_id, meta.model_revision) == (f"torchxrayvision/{WEIGHTS}", SHA)
    assert (meta.tokens_in, meta.tokens_out, meta.latency_s) == (0, 0, 0.5)
    assert meta.decoding.temperature == 0
