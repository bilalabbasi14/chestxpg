"""The transformers engine (decision 0016). Imported only by `loaders.load_engine`, in the models
environment; never at package import, never in CI.

A vision model (Qwen2.5-VL, MedGemma) loads with `AutoModelForImageTextToText` and its
processor, with the PIL image processor (`use_fast=False`, so that every image takes one code
path) and the fast tokenizer; a text model with `AutoModelForCausalLM` and its tokenizer. Both
load from the local copy, offline, or from the hub at the pinned revision. Qwen2.5-VL's
processor also builds a video processor, which needs torchvision (in the extra; no video is
ever given). The template's system part, when it has one, is the system turn; one user turn
holds the images, then the prompt, through the model's own chat template (decision 0017). The
pad token is the tokenizer's (its end-of-sequence token if it has none).

Temperature 0 is greedy decoding (`do_sample=False`, the model's sampling defaults cleared); a
temperature above 0 samples after seeding torch with the request's seed. Only the new tokens
are decoded, without special tokens. On a GPU the call is timed between synchronisations, and
that time is its GPU-seconds.
"""

import time
from collections.abc import Sequence
from typing import Any

import torch
import transformers

from chestxpg.models.config import ModelConfig
from chestxpg.models.engine import Generation

_DTYPES = {"bfloat16": torch.bfloat16, "float16": torch.float16, "float32": torch.float32}


class TransformersEngine:
    def __init__(self, model: ModelConfig) -> None:
        self.model = model
        local = model.path is not None
        source = str(model.path) if local else model.model_id
        pinned: dict[str, Any] = (
            {"local_files_only": True} if local else {"revision": model.revision}
        )
        device_map: Any = "auto" if model.device == "auto" else {"": model.device}
        dtype = _DTYPES[model.dtype]
        if model.is_vision:
            image_processor = transformers.AutoImageProcessor.from_pretrained(
                source, use_fast=False, **pinned
            )
            self._processor = transformers.AutoProcessor.from_pretrained(
                source, image_processor=image_processor, **pinned
            )
            self._model = transformers.AutoModelForImageTextToText.from_pretrained(
                source, dtype=dtype, device_map=device_map, **pinned
            )
        else:
            self._processor = transformers.AutoTokenizer.from_pretrained(source, **pinned)
            self._model = transformers.AutoModelForCausalLM.from_pretrained(
                source, dtype=dtype, device_map=device_map, **pinned
            )
        self._model.eval()
        tokenizer = getattr(self._processor, "tokenizer", self._processor)
        pad = tokenizer.pad_token_id
        self._pad_token_id = tokenizer.eos_token_id if pad is None else pad
        self.device = str(self._model.device)
        self.implementation = (
            f"transformers {transformers.__version__} ({type(self._model).__name__}); "
            f"torch {torch.__version__}"
        )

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
        messages: list[dict[str, Any]] = []
        if self.model.is_vision:
            if system:  # a processor's chat template reads content parts
                messages.append({"role": "system", "content": [{"type": "text", "text": system}]})
            content = [{"type": "image", "image": image} for image in images]
            content.append({"type": "text", "text": prompt})
            messages.append({"role": "user", "content": content})
        else:
            if images:
                raise ValueError("a text model takes no images")
            if system:
                messages.append({"role": "system", "content": system})
            messages.append({"role": "user", "content": prompt})
        inputs = self._processor.apply_chat_template(
            messages,
            add_generation_prompt=True,
            tokenize=True,
            return_dict=True,
            return_tensors="pt",
        ).to(self._model.device)
        for key, value in inputs.items():  # pixel values in the model's dtype
            if torch.is_floating_point(value):
                inputs[key] = value.to(self._model.dtype)
        options: dict[str, Any] = {
            "max_new_tokens": max_new_tokens,
            "pad_token_id": self._pad_token_id,
        }
        if temperature > 0:
            if seed is not None:
                torch.manual_seed(seed)
            options.update(do_sample=True, temperature=temperature)
        else:
            options.update(do_sample=False, temperature=None, top_p=None, top_k=None)
        on_gpu = self._model.device.type == "cuda"
        if on_gpu:
            torch.cuda.synchronize()
        start = time.perf_counter()
        with torch.inference_mode():
            output = self._model.generate(**inputs, **options)
        if on_gpu:
            torch.cuda.synchronize()
        latency = time.perf_counter() - start
        prompt_length = int(inputs["input_ids"].shape[1])
        new = output[0, prompt_length:]
        text = self._processor.decode(new, skip_special_tokens=True)
        return Generation(
            text=str(text),
            tokens_in=prompt_length,
            tokens_out=int(new.shape[0]),
            latency_s=latency,
            gpu_seconds=latency if on_gpu else None,
        )

    def peak_gpu_memory_bytes(self) -> int | None:
        if not torch.cuda.is_available():
            return None
        return int(
            sum(torch.cuda.max_memory_allocated(i) for i in range(torch.cuda.device_count()))
        )
