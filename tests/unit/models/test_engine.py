"""What the engine records of its image processor (decision 0017 amendment 2026-11-13). Each
vision family loads one pinned image processor, the PIL one its checkpoints were saved with;
any other class is refused, and the run manifest records the class and its settings. The
processors here are stand-ins: no transformers in the core install."""

import json
from enum import IntEnum
from typing import Any

import pytest

from chestxpg.models import BackendUnavailable, ModelConfig
from chestxpg.models.engine import image_processor_record

REVISION = "a" * 40


def model(family: str = "qwen2.5-vl") -> ModelConfig:
    return ModelConfig.from_mapping(
        {"family": family, "model_id": "some/model", "revision": REVISION}
    )


class Resampling(IntEnum):  # as Pillow's
    BICUBIC = 3


class _Processor:
    def __init__(self, settings: dict[str, Any]) -> None:
        self._settings = settings

    def to_dict(self) -> dict[str, Any]:
        return dict(self._settings)


class Qwen2VLImageProcessor(_Processor):
    pass


class Qwen2VLImageProcessorFast(_Processor):
    pass


SETTINGS = {
    "_processor_class": "Qwen2_5_VLProcessor",
    "image_processor_type": "Qwen2VLImageProcessor",
    "resample": Resampling.BICUBIC,
    "size": {"shortest_edge": 3136, "longest_edge": 12845056},
    "image_mean": (0.48145466, 0.4578275),
    "do_resize": True,
}


def test_the_record_gives_the_class_and_its_settings_as_json() -> None:
    record = image_processor_record(model(), Qwen2VLImageProcessor(SETTINGS))

    assert record == {
        "class": "Qwen2VLImageProcessor",
        "settings": {
            "do_resize": True,
            "image_mean": [0.48145466, 0.4578275],
            "resample": 3,
            "size": {"longest_edge": 12845056, "shortest_edge": 3136},
        },
    }
    assert list(record["settings"]) == sorted(record["settings"])
    assert json.loads(json.dumps(record)) == record


def test_the_fast_processor_is_refused() -> None:
    with pytest.raises(
        BackendUnavailable, match=r"Qwen2VLImageProcessorFast.*Qwen2VLImageProcessor"
    ):
        image_processor_record(model(), Qwen2VLImageProcessorFast(SETTINGS))


def test_a_text_model_has_no_image_processor() -> None:
    with pytest.raises(BackendUnavailable, match="text model"):
        image_processor_record(model("causal-lm"), Qwen2VLImageProcessor(SETTINGS))
