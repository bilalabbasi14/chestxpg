"""Model configuration (spec v0.7 §12.1, §12.4; decision 0016): each model is pinned by a
Hugging Face revision (a commit hash, never a branch) and loads from a local copy or that
revision; dtype, quantisation, the token cap and the device are part of it. One text model may
serve every text role, and each role is recorded separately for the run manifest."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.models import BackendsConfig, ModelConfig, ModelConfigError, ModelFamily, TextRole

REVISION = "a" * 40


def vlm(**changes: Any) -> dict[str, Any]:
    return {
        "family": "qwen2.5-vl",
        "model_id": "Qwen/Qwen2.5-VL-7B-Instruct",
        "revision": REVISION,
        "dtype": "bfloat16",
        "quantisation": "none",
        "max_new_tokens": 512,
        "device": "cuda:0",
    } | changes


def test_a_vlm_config_is_read() -> None:
    config = ModelConfig.model_validate(vlm())

    assert config.family is ModelFamily.QWEN2_5_VL
    assert config.is_vision
    assert config.path is None  # downloaded at the pinned revision at run time


def test_medgemma_is_the_alternative_vlm() -> None:
    config = ModelConfig.model_validate(vlm(family="medgemma", model_id="google/medgemma-4b-it"))

    assert config.family is ModelFamily.MEDGEMMA
    assert config.is_vision


def test_a_local_copy_is_given_by_path_with_the_revision_it_came_from(tmp_path: Path) -> None:
    config = ModelConfig.model_validate(vlm(path=str(tmp_path)))

    assert config.path == tmp_path
    assert config.revision == REVISION


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"revision": "main"}, "revision"),  # a branch moves: not a pin
        ({"revision": "A" * 40}, "revision"),
        ({"revision": "a" * 39}, "revision"),
        ({"family": "llava"}, "family"),
        ({"dtype": "int8"}, "dtype"),
        ({"max_new_tokens": 0}, "max_new_tokens"),
        ({"device": "gpu"}, "device"),
        ({"model_id": ""}, "model_id"),
        ({"temperature": 0.7}, "temperature"),  # decoding comes from the request (§9.2)
    ],
)
def test_an_invalid_model_config_is_refused(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ModelConfigError, match=message):
        ModelConfig.from_mapping(vlm(**changes))


@pytest.mark.parametrize("quantisation", ["bnb-4bit", "bnb-8bit", "gptq"])
def test_quantisation_other_than_none_is_refused_until_approved(quantisation: str) -> None:
    """Quantised loading needs bitsandbytes or similar, not approved (decision 0016)."""
    with pytest.raises(ModelConfigError, match="not approved"):
        ModelConfig.from_mapping(vlm(quantisation=quantisation))


@pytest.mark.parametrize("device", ["auto", "cpu", "cuda", "cuda:1"])
def test_devices(device: str) -> None:
    assert ModelConfig.from_mapping(vlm(device=device)).device == device


def test_precision_is_what_the_call_log_records_as_quantisation() -> None:
    assert ModelConfig.from_mapping(vlm()).precision == "none/bfloat16"


@pytest.mark.parametrize(
    ("family", "expected"),
    [
        ("qwen2.5-vl", "Qwen2VLImageProcessor"),
        ("medgemma", "Gemma3ImageProcessor"),
        ("causal-lm", None),
    ],
)
def test_each_vision_family_pins_its_pil_image_processor(family: str, expected: str | None) -> None:
    """The class its checkpoints were saved with, never the "fast" torchvision one
    (decision 0017 amendment 2026-11-13); a text model takes none."""
    assert ModelConfig.from_mapping(vlm(family=family)).image_processor == expected


def test_the_manifest_description_has_no_path(tmp_path: Path) -> None:
    described = ModelConfig.from_mapping(vlm(path=str(tmp_path))).describe()

    assert described == {
        "family": "qwen2.5-vl",
        "model_id": "Qwen/Qwen2.5-VL-7B-Instruct",
        "revision": REVISION,
        "source": "local",
        "dtype": "bfloat16",
        "quantisation": "none",
        "max_new_tokens": 512,
        "device": "cuda:0",
    }
    assert str(tmp_path) not in str(described)


# ---------------------------------------------------------------------------
# backends: the VLM and the text roles
# ---------------------------------------------------------------------------

ROLES = {role.value: "vlm" for role in TextRole}


def test_every_text_role_may_use_the_vlm_s_language_model() -> None:
    config = BackendsConfig.from_mapping({"vlm": vlm(), "roles": ROLES})

    assert {config.model_for(role) for role in TextRole} == {config.vlm}


def test_roles_may_use_a_separate_text_model() -> None:
    text = vlm(family="causal-lm", model_id="Qwen/Qwen2.5-7B-Instruct")
    roles = ROLES | {"verifier": "text", "controller": "text"}

    config = BackendsConfig.from_mapping(
        {"vlm": vlm(), "text_models": {"text": text}, "roles": roles}
    )

    assert config.model_for(TextRole.VERIFIER).model_id == "Qwen/Qwen2.5-7B-Instruct"
    assert config.model_for(TextRole.GUIDANCE) is config.vlm


def test_a_config_that_still_names_the_report_writer_says_why_it_is_refused() -> None:
    roles = ROLES | {"report_writer": "vlm"}

    with pytest.raises(ModelConfigError, match=r"report_writer.*rendered in code"):
        BackendsConfig.from_mapping({"vlm": vlm(), "roles": roles})


def test_the_manifest_records_each_role_separately() -> None:
    manifest = BackendsConfig.from_mapping({"vlm": vlm(), "roles": ROLES}).manifest()

    assert set(manifest) == {"vlm", *(role.value for role in TextRole)}
    assert manifest["controller"]["model"] == "vlm"
    assert manifest["controller"]["model_id"] == "Qwen/Qwen2.5-VL-7B-Instruct"


@pytest.mark.parametrize(
    ("mapping", "message"),
    [
        ({"vlm": vlm(family="causal-lm"), "roles": ROLES}, "vision"),
        ({"vlm": vlm(), "roles": {k: v for k, v in ROLES.items() if k != "verifier"}}, "verifier"),
        ({"vlm": vlm(), "roles": ROLES | {"guidance": "nowhere"}}, "nowhere"),
        ({"vlm": vlm(), "roles": ROLES | {"refiner": "vlm"}}, "refiner"),
        ({"vlm": vlm(), "roles": ROLES, "text_models": {"vlm": vlm()}}, "vlm"),
        ({"roles": ROLES}, "vlm"),
    ],
)
def test_an_invalid_backends_config_is_refused(mapping: dict[str, Any], message: str) -> None:
    with pytest.raises(ModelConfigError, match=message):
        BackendsConfig.from_mapping(mapping)


def test_a_config_file_is_read(tmp_path: Path) -> None:
    path = tmp_path / "models.yaml"
    path.write_text(yaml.safe_dump({"vlm": vlm(), "roles": ROLES}), encoding="utf-8")

    assert BackendsConfig.from_file(path).vlm.model_id == "Qwen/Qwen2.5-VL-7B-Instruct"


def test_a_missing_config_file_is_named_without_its_path(tmp_path: Path) -> None:
    with pytest.raises(ModelConfigError, match="cannot be read") as caught:
        BackendsConfig.from_file(tmp_path / "missing.yaml")

    assert str(tmp_path) not in str(caught.value)


# -- no final-check role (researcher decision 2026-11-19) -------------------------------------


def test_the_text_roles_are_guidance_controller_and_verifier() -> None:
    from chestxpg.backends.types import TextLLMRequest, TextLLMRole

    assert {role.value for role in TextRole} == {"guidance", "controller", "verifier"}
    assert {role.value for role in TextLLMRole} == {"verifier"}
    assert "report" not in TextLLMRequest.model_fields


def test_a_config_that_still_names_the_final_check_says_why_it_is_refused() -> None:
    roles = {"guidance": "vlm", "controller": "vlm", "verifier": "vlm", "final_check": "vlm"}

    with pytest.raises(ModelConfigError, match=r"final_check.*no model call"):
        BackendsConfig.from_mapping({"vlm": vlm(), "roles": roles})


# ---------------------------------------------------------------------------
# the example configuration (decision 0016 amendment 2026-11-20)
# ---------------------------------------------------------------------------

EXAMPLE = Path(__file__).resolve().parents[3] / "config" / "models.example.yaml"
PILOT_VLM = ("google/medgemma-4b-it", "290cda5eeccbee130f987c4ad74a59ae6f196408")


@pytest.mark.integrity
def test_the_example_configuration_is_valid_and_its_vlm_is_the_pilot_s() -> None:
    """MedGemma-4B at its pinned revision; every text role uses it, as the VLM in text mode."""
    config = BackendsConfig.from_file(EXAMPLE)

    assert config.vlm.family is ModelFamily.MEDGEMMA
    assert (config.vlm.model_id, config.vlm.revision) == PILOT_VLM
    assert set(config.roles) == set(TextRole)
    assert set(config.roles.values()) == {"vlm"}
