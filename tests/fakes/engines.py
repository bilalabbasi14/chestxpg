"""A fake generation engine for the model-backend tests (decisions 0016, 0017): it records what
it was given, system part included, and replies from a script, so that the backends run
without torch, transformers or any weights."""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml

from chestxpg.models import Generation, ModelConfig

Reply = str | Exception | Callable[[str, list[Any]], str]


class FakeEngine:
    implementation = "fake engine"

    def __init__(
        self, model: ModelConfig, replies: Sequence[Reply] = ("{}",), *, gpu: bool = False
    ):
        self.model = model
        self.device = "cuda:0" if gpu else "cpu"
        self.image_processor: dict[str, Any] | None = (
            {"class": model.image_processor, "settings": {"fake": True}}
            if model.is_vision
            else None
        )
        # what a real engine records of the machine and the model's placement (decision 0018)
        gpus = [{"name": "Fake GPU", "memory_gib": 1.0}] if gpu else []
        self.environment: dict[str, Any] = {
            "python": "3.11.0",
            "packages": {"torch": None, "transformers": None, "accelerate": None},
            "cuda": {"torch_build": None, "driver": None, "driver_cuda": None},
            "gpus": gpus,
            "gpu_count": len(gpus),
        }
        self.device_map: dict[str, str] = {"": self.device}
        self._replies = list(replies)
        self._gpu = gpu
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        prompt: str,
        images: Sequence[Any],
        *,
        system: str | None = None,
        max_new_tokens: int,
        temperature: float,
        seed: int | None,
    ) -> Generation:
        call = {
            "prompt": prompt,
            "system": system,
            "images": list(images),
            "max_new_tokens": max_new_tokens,
            "temperature": temperature,
            "seed": seed,
        }
        self.calls.append(call)
        reply = self._replies[min(len(self.calls) - 1, len(self._replies) - 1)]
        if isinstance(reply, Exception):
            raise reply
        text = reply(prompt, list(images)) if callable(reply) else reply
        return Generation(
            text=text,
            tokens_in=len(prompt.split()) + 100 * len(images),
            tokens_out=len(text.split()),
            latency_s=0.25,
            gpu_seconds=0.25 if self._gpu else None,
        )

    def peak_gpu_memory_bytes(self) -> int | None:
        return 2**30 if self._gpu else None


# Templates for every ID the backends tests use: each names the fields it renders. A mapping
# has a system and a user part; a string is the user part alone.
TEMPLATES: dict[str, Any] = {
    "quality_v1": {"system": "READER", "user": "QUALITY {region_list}"},
    "assess_region:*": {
        "system": "READER",
        "user": "ASSESS {region_display}: {finding_concepts} | {yes_no_questions} {quality_note}",
    },
    "zoom:*": "ZOOM {crop_side} {concept_id}",
    "probe:*": "PROBE {concept_id} {concept_sides}",
    "arm_a_findings_v1": {"system": "RADIOLOGIST", "user": "FINDINGS"},
    "guidance_v1": "GUIDE {current_node} {subgraph_text}",
    "controller_v1": "CONTROL {advice} | {admissible_actions} | {calls_available}",
    "verifier:*": "VERIFY {evidence_table}",
}

# The fragments the field builders render (decision 0017), in a form the tests can read.
FRAGMENTS = {
    "quality_note": "NOTE {flagged_region_displays}",
    "strict_retry": "STRICT",
    "concept_line": "{concept_id}={concept_display} <{sides}|{zones}>",
    "other_line": "OTHER <{sides}>",
    "yes_no_question": "{concept_id}?",
    "region_heading": "[{region_id}|{region_display}]",
    "region_line": "{region_id}={region_display}",
    "hop_heading": "HOP {hop}",
    "no_transitions": "NONE",
    "no_advice": "NO ADVICE",
    "proceed_action": "proceed=go on",
    "yes_no_part": "Q2 {region_id}: {yes_no_questions}",
    "yes_no_part_merged": "Q2M: {yes_no_questions}",
    "findings_part": "P1 {region_id}: {finding_concepts}",
    "findings_part_merged": "P1M: {finding_concepts}",
    "findings_part_other_only": "P1 OTHER ONLY {region_id}",
    "findings_part_other_only_merged": "P1M OTHER ONLY",
}


def template_set_file(
    path: Path, *, status: str = "draft", options: dict[str, bool] | None = None
) -> Path:
    content: dict[str, Any] = {
        "id": "fixture-set",
        "status": status,
        "fragments": FRAGMENTS,
        "tools": {"second_read_v1": "classifier"},
        "templates": TEMPLATES,
    }
    if options is not None:
        content["options"] = options
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path
