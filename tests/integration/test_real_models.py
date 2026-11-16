"""The real VLM and text-LLM backends on a synthetic image (decision 0016). Marked `gpu`: skipped
unless pytest runs with --gpu, in the models environment, with a model configuration:

    CHESTXPG_MODELS_CONFIG   a models YAML (see config/models.example.yaml)

    UV_PROJECT_ENVIRONMENT=.venv-models uv sync --extra models
    UV_PROJECT_ENVIRONMENT=.venv-models uv run pytest --gpu tests/integration/test_real_models.py

The image is a grey square drawn here: no dataset image is used. A configuration that names a
hub revision without a local path downloads that revision first."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from chestxpg.backends.types import (
    DecodingParams,
    TextLLMRequest,
    TextLLMRole,
    VLMFreeTextRequest,
    VLMRequest,
)
from chestxpg.executor.runners._verify import VERIFIER_SCHEMA
from chestxpg.models import BackendsConfig, ImageStore, build_backends, load_template_set
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH

pytestmark = pytest.mark.gpu

ZERO = DecodingParams(temperature=0)


@pytest.fixture(scope="module")
def backends(tmp_path_factory: pytest.TempPathFactory) -> Any:
    pil = pytest.importorskip("PIL.Image")
    pytest.importorskip("torch")
    pytest.importorskip("transformers")
    value = os.environ.get("CHESTXPG_MODELS_CONFIG")
    if not value:
        pytest.skip("set CHESTXPG_MODELS_CONFIG")
    folder = tmp_path_factory.mktemp("synthetic-image")
    pil.new("RGB", (448, 448), (96, 96, 96)).save(folder / "grey.png")
    templates = load_template_set(
        REPO_ROOT / "config" / "templates" / "smoke_placeholder.yaml", allow_placeholder=True
    )
    return build_backends(
        BackendsConfig.from_file(Path(value)),
        templates,
        ImageStore.from_directory(folder),
        load_vocabulary(SPEC_VOCAB_PATH),
    )


def _image(backends: Any) -> str:
    (ref,) = backends.images.refs()
    return str(ref)


def test_free_text_findings_are_deterministic_at_temperature_zero(backends: Any) -> None:
    request = VLMFreeTextRequest(
        call_id="a1",
        template_id="arm_a_findings_v1",
        image_ref=_image(backends),
        decoding=ZERO,
    )

    first, second = backends.vlm.describe(request), backends.vlm.describe(request)

    assert first.raw_output == second.raw_output
    assert first.meta.tokens_in > 0 and first.meta.tokens_out > 0
    assert first.meta.model_revision == backends.config.vlm.revision
    assert first.meta.template_hash is not None


@pytest.mark.parametrize("crop", [None, "crop:right", "crop:left"])
def test_a_region_read_returns_raw_text_on_the_image_and_each_crop(
    backends: Any, crop: str | None
) -> None:
    request = VLMRequest(
        call_id="r1",
        template_id="assess_region:pleura",
        image_ref=_image(backends),
        crop=crop,
        finding_concepts=["PLEURAL_EFFUSION", "PNEUMOTHORAX", "OTHER"],
        yes_no_concepts=["PLEURAL_EFFUSION", "PNEUMOTHORAX"],
        output_schema_id="region_findings_v2:pleura",
        output_schema={"type": "object"},
        decoding=ZERO,
    )

    response = backends.vlm.query(request)

    assert isinstance(response.raw_output, str)
    assert response.parsed is None or isinstance(response.parsed, dict)


def test_a_text_role_answers_without_an_image(backends: Any) -> None:
    request = TextLLMRequest(
        call_id="t1",
        role=TextLLMRole.VERIFIER,
        template_id="verifier:V1",
        output_schema=VERIFIER_SCHEMA,  # the template injects it, as the verifier runner sends it
        decoding=ZERO,
    )

    response = backends.text_llm.generate(request)

    assert response.meta.tokens_out > 0


def test_the_vlm_runs_its_family_s_pil_image_processor(backends: Any) -> None:
    """The pinned class, recorded with its settings (decision 0017 amendment 2026-11-13)."""
    record = backends.manifest_config()["models"]["vlm"]["image_processor"]

    assert record["class"] == backends.config.vlm.image_processor
    assert record["settings"]
    assert json.loads(json.dumps(record)) == record


def test_the_manifest_records_the_machine_and_the_software(backends: Any) -> None:
    """Decision 0018: the real engine fills in what the fake one stands in for."""
    config = backends.manifest_config()
    environment = config["environment"]

    assert all(environment["packages"][name] for name in ("torch", "transformers", "accelerate"))
    assert environment["gpu_count"] == len(environment["gpus"])
    assert set(environment["cuda"]) == {"torch_build", "driver", "driver_cuda"}
    assert config["models"]["vlm"]["device_map"]
    assert all(isinstance(v, str) for v in config["models"]["vlm"]["device_map"].values())
    assert json.loads(json.dumps(config)) == config


def test_peak_gpu_memory_is_reported_on_a_gpu(backends: Any) -> None:
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("no GPU")

    assert (backends.peak_gpu_memory_bytes() or 0) > 0


def test_the_real_classifier_reads_a_synthetic_image(tmp_path: Path) -> None:
    """The pinned TorchXRayVision weights, loaded from the configured local file after its
    hash check, on a grey square: only the labels the weights support, each in [0, 1]."""
    pil = pytest.importorskip("PIL.Image")
    pytest.importorskip("torch")
    pytest.importorskip("torchxrayvision")
    value = os.environ.get("CHESTXPG_MODELS_CONFIG")
    if not value:
        pytest.skip("set CHESTXPG_MODELS_CONFIG")
    config = BackendsConfig.from_file(Path(value)).classifier
    if config is None:
        pytest.skip("the model configuration has no classifier")
    from chestxpg.backends.types import ClassifierRequest
    from chestxpg.models.classifier import XrvClassifier, load_xrv

    pil.new("RGB", (512, 512), (96, 96, 96)).save(tmp_path / "grey.png")
    images = ImageStore.from_directory(tmp_path)
    model = load_xrv(config)
    (ref,) = images.refs()
    response = XrvClassifier(model, images.load, config).predict(
        ClassifierRequest(call_id="c", image_ref=ref)
    )

    assert set(response.probabilities) == set(model.labels)
    assert all(0.0 <= p <= 1.0 for p in response.probabilities.values())
