"""What a run records of the machine and the software its models ran on (decision 0018), for the
run manifest: the GPUs, the driver and CUDA versions, the torch, transformers and accelerate
versions, and where each part of a model was placed (its device map).

The helpers here import nothing from the `models` extra, so they are testable in the core
install; the transformers engine (`_hf`) gives them what torch reports. `nvidia-smi` is asked
for the driver and the CUDA version it supports: torch reports only the CUDA version it was
built for. Without `nvidia-smi` both are unknown (None), never a guess.
"""

import platform
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from importlib.metadata import PackageNotFoundError, version
from typing import Any

RUNTIME_PACKAGES = ("torch", "transformers", "accelerate", "torchxrayvision")

_DRIVER = re.compile(r"Driver Version:\s*([0-9][0-9.]*)")
_DRIVER_CUDA = re.compile(r"CUDA Version:\s*([0-9][0-9.]*)")
NVIDIA_SMI_TIMEOUT_S = 10


def package_versions(
    names: Sequence[str], version: Callable[[str], str] = version
) -> dict[str, str | None]:
    """Each package's installed version, or None if it is not installed."""
    out: dict[str, str | None] = {}
    for name in names:
        try:
            out[name] = version(name)
        except PackageNotFoundError:
            out[name] = None
    return out


def nvidia_smi_output(run: Callable[..., Any] = subprocess.run) -> str | None:
    """`nvidia-smi`'s report, or None if it is missing, fails or hangs."""
    try:
        done = run(
            ["nvidia-smi"],
            capture_output=True,
            text=True,
            check=True,
            timeout=NVIDIA_SMI_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    output: str = done.stdout
    return output


def driver_info(nvidia_smi: str | None) -> dict[str, str | None]:
    """The driver version and the CUDA version it supports, from `nvidia-smi`'s header."""
    text = nvidia_smi or ""
    driver, cuda = _DRIVER.search(text), _DRIVER_CUDA.search(text)
    return {
        "driver": driver.group(1) if driver else None,
        "driver_cuda": cuda.group(1) if cuda else None,
    }


def plain_device_map(raw: Mapping[str, Any]) -> dict[str, str]:
    """A model's device map with every device as torch names it: accelerate gives a GPU as
    its index (`0` is `cuda:0`), and anything else ("cpu", "disk") by name."""
    return {
        str(part): f"cuda:{device}" if isinstance(device, int) else str(device)
        for part, device in raw.items()
    }


def runtime_environment(
    gpus: Sequence[Mapping[str, Any]],
    *,
    cuda: str | None,
    nvidia_smi: str | None,
    version: Callable[[str], str] = version,
) -> dict[str, Any]:
    """The `environment` section of the run manifest. `gpus`: each GPU's name and memory
    (GiB), as torch reports them; `cuda`: the CUDA version torch was built for."""
    return {
        "python": platform.python_version(),
        "packages": package_versions(RUNTIME_PACKAGES, version),
        "cuda": {"torch_build": cuda, **driver_info(nvidia_smi)},
        "gpus": [dict(gpu) for gpu in gpus],
        "gpu_count": len(gpus),
    }
