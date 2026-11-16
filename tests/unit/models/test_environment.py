"""What the run manifest records of the machine and the software a model ran on (decision
0018): the GPUs, the driver and CUDA versions, the torch, transformers, accelerate and
torchxrayvision versions, and where each part of the model was placed. The values are given
here: the core install has no torch and CI no GPU."""

import platform
from importlib.metadata import PackageNotFoundError

from chestxpg.models.environment import (
    RUNTIME_PACKAGES,
    driver_info,
    nvidia_smi_output,
    package_versions,
    plain_device_map,
    runtime_environment,
)

NVIDIA_SMI = """Sat Nov 15 20:00:00 2026
+-----------------------------------------------------------------------------------------+
| NVIDIA-SMI 580.82.07              Driver Version: 580.82.07      CUDA Version: 13.0     |
|-----------------------------------------+------------------------+----------------------+
| GPU  Name                 Persistence-M | Bus-Id          Disp.A | Volatile Uncorr. ECC |
|   0  Tesla T4                       Off |   00000000:00:04.0 Off |                    0 |
"""
VERSIONS = {
    "torch": "2.9.1+cu128",
    "transformers": "4.57.6",
    "accelerate": "1.12.0",
    "torchxrayvision": "1.5.7",
}


def lookup(name: str) -> str:
    if name in VERSIONS:
        return VERSIONS[name]
    raise PackageNotFoundError(name)


def test_the_driver_and_its_cuda_version_come_from_nvidia_smi() -> None:
    assert driver_info(NVIDIA_SMI) == {"driver": "580.82.07", "driver_cuda": "13.0"}


def test_without_nvidia_smi_the_driver_is_unknown() -> None:
    unknown = {"driver": None, "driver_cuda": None}

    assert driver_info(None) == driver_info("no GPU here") == unknown


def test_nvidia_smi_that_is_missing_or_fails_gives_no_output() -> None:
    def missing(*args: object, **kwargs: object) -> object:
        raise FileNotFoundError("nvidia-smi")

    assert nvidia_smi_output(run=missing) is None


def test_package_versions_name_each_package_or_none() -> None:
    def partial(name: str) -> str:
        if name == "accelerate":
            raise PackageNotFoundError(name)
        return lookup(name)

    assert RUNTIME_PACKAGES == ("torch", "transformers", "accelerate", "torchxrayvision")
    assert package_versions(RUNTIME_PACKAGES, partial) == {
        "torch": "2.9.1+cu128",
        "transformers": "4.57.6",
        "accelerate": None,
        "torchxrayvision": "1.5.7",
    }


def test_a_device_map_names_each_part_s_device() -> None:
    """accelerate gives a GPU as its index; the manifest names it as torch does."""
    raw = {"model.visual": 0, "model.language_model": 1, "lm_head": 1, "spare": "cpu"}

    assert plain_device_map(raw) == {
        "model.visual": "cuda:0",
        "model.language_model": "cuda:1",
        "lm_head": "cuda:1",
        "spare": "cpu",
    }


def test_the_runtime_environment_has_every_field() -> None:
    gpus = [{"name": "Tesla T4", "memory_gib": 14.6}] * 2

    environment = runtime_environment(gpus, cuda="12.8", nvidia_smi=NVIDIA_SMI, version=lookup)

    assert environment == {
        "python": platform.python_version(),
        "packages": VERSIONS,
        "cuda": {"torch_build": "12.8", "driver": "580.82.07", "driver_cuda": "13.0"},
        "gpus": gpus,
        "gpu_count": 2,
    }


def test_the_classifier_library_version_is_recorded() -> None:
    assert "torchxrayvision" in RUNTIME_PACKAGES
