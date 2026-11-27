"""The refiner backend on a fake engine, with the real refiner template set (spec v0.8 §7.3;
decision 0024): no image, the request's data rendered as JSON, the retry note only on a
retry, the first JSON object of the reply parsed."""

import json
from pathlib import Path
from typing import Any

import pytest

from chestxpg.backends.types import DecodingParams, RefinerRequest
from chestxpg.evolution import operation_set_schema
from chestxpg.models import ModelConfig, load_template_set
from chestxpg.models.config import BackendsConfig
from chestxpg.models.errors import ModelConfigError
from chestxpg.models.refiner import ModelRefiner
from tests.fakes.engines import FakeEngine

REPO = Path(__file__).resolve().parents[3]
REFINER_SET = REPO / "config" / "templates" / "refiner_v1.yaml"


def model() -> ModelConfig:
    return ModelConfig.from_mapping(
        {"family": "qwen2.5-vl", "model_id": "m", "revision": "b" * 40, "max_new_tokens": 1024}
    )


def request(**changes: Any) -> RefinerRequest:
    fields: dict[str, Any] = {
        "call_id": "c1",
        "template_id": "refiner_v1",
        "graph": {"graph_id": "g-under-test"},
        "library": {"node_types": {"ZOOM": {"crop": ["crop:left"]}}},
        "statistics": {"studies": 7},
        "output_schema": operation_set_schema(),
        "decoding": DecodingParams(temperature=0),
    }
    return RefinerRequest(**(fields | changes))


def test_renders_the_request_as_json_and_parses_the_reply() -> None:
    reply = 'Here: {"operations": [], "rationale": "none"} done'
    engine = FakeEngine(model(), [reply])
    refiner = ModelRefiner(engine, load_template_set(REFINER_SET))
    response = refiner.propose(request())
    (call,) = engine.calls
    assert call["images"] == []
    assert '"graph_id":"g-under-test"' in call["prompt"]
    assert '"studies":7' in call["prompt"]
    assert "None yet." in call["prompt"]  # no rejections
    assert "could not be used" not in call["prompt"]
    assert call["system"] is not None
    assert response.parsed == {"operations": [], "rationale": "none"}
    assert response.raw_output == reply


def test_retry_note_and_rejections() -> None:
    engine = FakeEngine(model(), ["no json"])
    refiner = ModelRefiner(engine, load_template_set(REFINER_SET))
    rejected = {"operations": [{"op": "delete_node", "id": "x"}], "reason": "B2"}
    response = refiner.propose(request(retry_code="no_json", rejections=[rejected]))
    prompt = engine.calls[0]["prompt"]
    assert "could not be used (no_json)" in prompt
    assert json.dumps(rejected, sort_keys=True, separators=(",", ":")) in prompt
    assert response.parsed is None


def _config(**changes: Any) -> dict[str, Any]:
    base = {
        "vlm": {"family": "qwen2.5-vl", "model_id": "m", "revision": "b" * 40,
                "max_new_tokens": 1024},
        "roles": {"guidance": "vlm", "controller": "vlm", "verifier": "vlm"},
    }  # fmt: skip
    return base | changes


def test_refiner_model_is_optional_and_named_like_a_role() -> None:
    plain = BackendsConfig.from_mapping(_config())
    assert plain.refiner is None and "refiner" not in plain.manifest()
    with pytest.raises(ModelConfigError):
        plain.refiner_model()
    configured = BackendsConfig.from_mapping(_config(refiner="vlm"))
    assert configured.refiner_model() == configured.vlm
    assert configured.manifest()["refiner"]["model"] == "vlm"
    with pytest.raises(ModelConfigError):
        BackendsConfig.from_mapping(_config(refiner="unknown"))


def test_too_long_retry_has_its_own_note() -> None:
    engine = FakeEngine(model(), ["{}"])
    refiner = ModelRefiner(engine, load_template_set(REFINER_SET))
    refiner.propose(request(retry_code="too_long"))
    prompt = engine.calls[0]["prompt"]
    assert "was too long and was cut off" in prompt
    assert "could not be used" not in prompt
