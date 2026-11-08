"""A fake generation engine for the model-backend tests (decision 0016): it records what it was
given and replies from a script, so that the backends run without torch, transformers or any
weights."""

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
        self._replies = list(replies)
        self._gpu = gpu
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        prompt: str,
        images: Sequence[Any],
        *,
        max_new_tokens: int,
        temperature: float,
        seed: int | None,
    ) -> Generation:
        call = {
            "prompt": prompt,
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


# Templates for every ID the backends tests use: each names the fields it renders.
TEMPLATES = {
    "quality_v1": "QUALITY {quality_flags}",
    "assess_region:*": (
        "ASSESS {image_input} {finding_concepts} {yes_no_concepts} {output_schema_id}"
    ),
    "zoom:*": "ZOOM {image_input} {finding_concepts}",
    "probe:*": "PROBE {finding_concepts}",
    "single_pass:*": "FINDINGS",
    "guidance_v1": "GUIDE {state_summary} {subgraph_hops}",
    "controller_v1": "CONTROL {advice} {admissible} {calls_remaining}",
    "report_writer_v1": "WRITE {role} {evidence}",
    "verifier:*": "VERIFY {role} {evidence}",
    "final_check:*": "CHECK {role} {report}",
}


def template_set_file(path: Path, *, status: str = "draft") -> Path:
    path.write_text(
        yaml.safe_dump({"id": "fixture-set", "status": status, "templates": TEMPLATES}),
        encoding="utf-8",
    )
    return path
