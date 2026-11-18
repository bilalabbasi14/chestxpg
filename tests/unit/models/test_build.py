"""Building the run's backends from one configuration (decision 0016): one engine per distinct
model, so that a model serving several roles is loaded once; every role recorded separately for
the run manifest, with the template set; the classifier a marked placeholder."""

from pathlib import Path
from typing import Any

import pytest

from chestxpg.backends.types import ClassifierRequest, TextLLMRole
from chestxpg.models import (
    BackendsConfig,
    ImageStore,
    ModelConfig,
    ModelConfigError,
    TextRole,
    build_backends,
    load_template_set,
)
from chestxpg.vocab import load_vocabulary
from tests.conftest import FIXTURES_DIR
from tests.fakes.engines import FakeEngine, template_set_file

REVISION = "c" * 40


def _config(**text_roles: str) -> BackendsConfig:
    vlm = {"family": "qwen2.5-vl", "model_id": "Qwen/Qwen2.5-VL-7B-Instruct", "revision": REVISION}
    text = {"family": "causal-lm", "model_id": "Qwen/Qwen2.5-7B-Instruct", "revision": REVISION}
    roles = {role.value: "vlm" for role in TextRole} | text_roles
    return BackendsConfig.from_mapping({"vlm": vlm, "text_models": {"text": text}, "roles": roles})


@pytest.fixture
def images(tmp_path: Path) -> ImageStore:
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "a.png").write_bytes(b"public image")
    return ImageStore.from_directory(tmp_path / "images")


def _build(config: BackendsConfig, tmp_path: Path, images: ImageStore, *, gpu: bool = False) -> Any:
    loaded: list[ModelConfig] = []

    def load_engine(model: ModelConfig) -> FakeEngine:
        loaded.append(model)
        return FakeEngine(model, gpu=gpu)

    templates = load_template_set(template_set_file(tmp_path / "t.yaml"))
    vocabulary = load_vocabulary(FIXTURES_DIR / "vocab" / "validator.yaml")
    return build_backends(config, templates, images, vocabulary, load_engine=load_engine), loaded


def test_a_model_serving_every_role_is_loaded_once(tmp_path: Path, images: ImageStore) -> None:
    backends, loaded = _build(_config(), tmp_path, images)

    assert [m.model_id for m in loaded] == ["Qwen/Qwen2.5-VL-7B-Instruct"]
    for role in TextRole:
        assert backends.engine_for(role) is backends.vlm.engine
    assert backends.controller.engine is backends.guidance.engine is backends.vlm.engine


def test_roles_on_another_model_share_its_one_engine(tmp_path: Path, images: ImageStore) -> None:
    backends, loaded = _build(_config(final_check="text", verifier="text"), tmp_path, images)

    assert [m.model_id for m in loaded] == [
        "Qwen/Qwen2.5-VL-7B-Instruct",
        "Qwen/Qwen2.5-7B-Instruct",
    ]
    assert backends.engine_for(TextRole.FINAL_CHECK) is backends.engine_for(TextRole.VERIFIER)
    assert backends.engine_for(TextRole.GUIDANCE) is backends.vlm.engine


def test_the_verifier_and_final_check_can_use_different_models(
    tmp_path: Path, images: ImageStore
) -> None:
    """The text-LLM protocol serves two roles, the reviews (no writer: spec v0.7.3 W-1);
    each request is sent to its role's model."""
    from chestxpg.backends.types import DecodingParams, TextLLMRequest
    from chestxpg.state import Report

    backends, _ = _build(_config(final_check="text"), tmp_path, images)
    verifier = TextLLMRequest(
        call_id="v", role=TextLLMRole.VERIFIER, template_id="verifier:V1",
        decoding=DecodingParams(temperature=0),
    )  # fmt: skip
    report = Report(text="No big heart.", version=1)
    review = verifier.model_copy(
        update={
            "role": TextLLMRole.FINAL_CHECK,
            "template_id": "final_check:F1",
            "report": report,
        }
    )

    assert backends.text_llm.generate(review).meta.model_id == "Qwen/Qwen2.5-7B-Instruct"
    assert backends.text_llm.generate(verifier).meta.model_id == "Qwen/Qwen2.5-VL-7B-Instruct"
    assert set(TextLLMRole) == {TextLLMRole.VERIFIER, TextLLMRole.FINAL_CHECK}


def test_the_manifest_config_records_each_role_the_templates_and_the_classifier(
    tmp_path: Path, images: ImageStore
) -> None:
    backends, _ = _build(_config(final_check="text"), tmp_path, images)

    config = backends.manifest_config()

    assert set(config["models"]) == {"vlm", *(r.value for r in TextRole)}
    assert config["models"]["final_check"]["model_id"] == "Qwen/Qwen2.5-7B-Instruct"
    assert "report_writer" not in config["models"]
    assert config["models"]["vlm"]["implementation"] == "fake engine"
    # the image processor that ran, class and settings (decision 0017 amendment
    # 2026-11-13); the text roles take no image
    assert config["models"]["vlm"]["image_processor"] == {
        "class": "Qwen2VLImageProcessor",
        "settings": {"fake": True},
    }
    assert not any("image_processor" in config["models"][r.value] for r in TextRole)
    assert config["templates"] == {
        "id": "fixture-set",
        "status": "draft",
        "sha256": backends.templates.sha256,
    }
    assert config["classifier"] == "none (placeholder: no second-read classifier is built)"


def test_the_manifest_config_records_the_environment_and_each_model_s_placement(
    tmp_path: Path, images: ImageStore
) -> None:
    """Decision 0018: GPUs, driver and CUDA, package versions; per role its dtype (already
    recorded) and its device map."""
    backends, _ = _build(_config(final_check="text"), tmp_path, images, gpu=True)

    config = backends.manifest_config()

    assert config["environment"] == backends.vlm.engine.environment
    assert config["environment"]["gpu_count"] == 1
    assert config["models"]["vlm"]["device_map"] == {"": "cuda:0"}
    for role in TextRole:
        assert config["models"][role.value]["device_map"] == backends.engine_for(role).device_map
        assert "dtype" in config["models"][role.value]


def test_the_placeholder_classifier_gives_no_probabilities(
    tmp_path: Path, images: ImageStore
) -> None:
    backends, _ = _build(_config(), tmp_path, images)

    response = backends.classifier.predict(ClassifierRequest(call_id="s", image_ref="0" * 64))

    assert response.probabilities == {}
    assert response.meta.model_id == "none"


def test_peak_gpu_memory_is_the_largest_engine_s(tmp_path: Path, images: ImageStore) -> None:
    on_gpu, _ = _build(_config(final_check="text"), tmp_path, images, gpu=True)
    on_cpu, _ = _build(_config(), tmp_path, images)

    assert on_gpu.peak_gpu_memory_bytes() == 2**30
    assert on_cpu.peak_gpu_memory_bytes() is None


def test_the_executor_backends_are_the_model_backends(tmp_path: Path, images: ImageStore) -> None:
    backends, _ = _build(_config(), tmp_path, images)

    executor_backends = backends.executor_backends()

    assert executor_backends.vlm is backends.vlm
    assert executor_backends.guidance is backends.guidance
    assert executor_backends.text_llm is backends.text_llm


def test_the_backends_render_with_the_vocabulary_they_are_given(
    tmp_path: Path, images: ImageStore
) -> None:
    """Display names come from the run's vocabulary (decision 0017, item 5)."""
    backends, _ = _build(_config(), tmp_path, images)

    assert backends.vlm.vocabulary is backends.vocabulary
    assert backends.text_llm.by_role[TextLLMRole.VERIFIER].vocabulary is backends.vocabulary


# -- the second-read classifier (decision 0019) -------------------------------------------------


class _FakeClassifierModel:
    labels = ("Cardiomegaly", "Effusion")

    def predict(self, image: Any) -> dict[str, float]:
        return {"Cardiomegaly": 0.9, "Effusion": 0.1}


def _with_classifier(tmp_path: Path) -> BackendsConfig:
    classifier = {
        "library": "torchxrayvision",
        "weights": "densenet121-res224-all",
        "weights_file": "w.pt",
        "weights_dir": str(tmp_path / "xrv"),
        "weights_sha256": "a" * 64,
    }
    data = _config().model_dump(mode="json") | {"classifier": classifier}
    return BackendsConfig.from_mapping(data)


def _build_classifier(tmp_path: Path, images: ImageStore, table: Any = None) -> Any:
    loaded: list[Any] = []

    def load_classifier(config: Any) -> _FakeClassifierModel:
        loaded.append(config)
        return _FakeClassifierModel()

    templates = load_template_set(template_set_file(tmp_path / "t.yaml"))
    vocabulary = load_vocabulary(FIXTURES_DIR / "vocab" / "validator.yaml")
    backends = build_backends(
        _with_classifier(tmp_path),
        templates,
        images,
        vocabulary,
        load_engine=lambda model: FakeEngine(model),
        load_classifier=load_classifier,
        classifier_table=table,
    )
    return backends, loaded


def test_a_configured_classifier_is_built_and_recorded_without_its_folder(
    tmp_path: Path, images: ImageStore
) -> None:
    backends, loaded = _build_classifier(tmp_path, images)
    (ref,) = images.refs()
    classifier = backends.executor_backends().classifier
    assert classifier is backends.classifier and classifier.load_image == images.load
    classifier.load_image = lambda ref, crop: "the image"  # no Pillow in this environment

    response = classifier.predict(ClassifierRequest(call_id="c", image_ref=ref))
    assert response.probabilities == {"Cardiomegaly": 0.9, "Effusion": 0.1}
    assert len(loaded) == 1
    recorded = backends.manifest_config()["classifier"]
    assert recorded["weights"] == "densenet121-res224-all"
    assert recorded["weights_sha256"] == "a" * 64
    assert recorded["labels"] == ["Cardiomegaly", "Effusion"]
    assert str(tmp_path) not in repr(recorded)


def test_a_table_label_the_weights_do_not_output_is_refused(
    tmp_path: Path, images: ImageStore
) -> None:
    from chestxpg.executor.runners import ClassifierLabel

    table = {
        "Cardiomegaly": ClassifierLabel(concept="BIG_HEART", threshold=0.5),
        "Hernia": ClassifierLabel(concept="LUNG_SPOT", threshold=0.5),
    }
    with pytest.raises(ModelConfigError, match="Hernia"):
        _build_classifier(tmp_path, images, table)


def test_another_template_set_reuses_the_loaded_models(tmp_path: Path, images: ImageStore) -> None:
    """Decision 0020: several template sets on one model, which is loaded once."""
    backends, loaded = _build(_config(final_check="text"), tmp_path, images)
    other = load_template_set(
        template_set_file(tmp_path / "other.yaml", options={"region_description": True})
    )

    again = backends.with_templates(other)

    assert len(loaded) == 2  # the VLM and the text model, not loaded again
    assert again.templates is other and again.vlm.templates is other
    assert again.vlm.engine is backends.vlm.engine
    assert again.engine_for(TextRole.FINAL_CHECK) is backends.engine_for(TextRole.FINAL_CHECK)
    assert again.classifier is backends.classifier
    assert again.manifest_config()["templates"]["sha256"] == other.sha256
    assert backends.templates is not other  # the first backends are unchanged
