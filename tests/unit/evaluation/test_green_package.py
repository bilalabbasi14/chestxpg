"""The GREEN adapter (decision 0015): GREEN's own package does the prompt, the chat template,
greedy decoding and the output clean-up; the adapter loads it from a local model directory and
passes the (reference, candidate) pairs in order. Here the package and torch are fakes, so the
adapter's part runs without the evaluators extra."""

import sys
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any, ClassVar

import pytest

from chestxpg.evaluation import EvaluationError, load_green_model


class FakeGreen:
    instances: ClassVar[list["FakeGreen"]] = []

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.calls: list[tuple[list[str], list[str]]] = []
        FakeGreen.instances.append(self)
        print("Loading GREEN")  # GREEN's class prints progress

    def __call__(self, refs: list[str], hyps: list[str]) -> tuple[Any, ...]:
        self.calls.append((list(refs), list(hyps)))
        print("Processing data...making prompts")
        analyses = [f"output for {r} / {h}" for r, h in zip(refs, hyps, strict=True)]
        return None, None, [0.0] * len(refs), None, {"green_analysis": analyses}


def _fake_torch(gpus: int) -> types.ModuleType:
    torch = types.ModuleType("torch")
    torch.__version__ = "0.0-fake"  # type: ignore[attr-defined]
    torch.cuda = types.SimpleNamespace(  # type: ignore[attr-defined]
        is_available=lambda: gpus > 0, device_count=lambda: gpus
    )
    return torch


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    FakeGreen.instances = []
    green = types.ModuleType("green_score")
    green.GREEN = FakeGreen  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "green_score", green)
    monkeypatch.setitem(sys.modules, "torch", _fake_torch(0))
    yield


def test_the_package_is_loaded_from_the_local_directory_on_the_cpu_without_summaries(
    fakes: None, tmp_path: Path
) -> None:
    load_green_model(tmp_path)

    (green,) = FakeGreen.instances
    assert green.kwargs["model_name"] == str(tmp_path)
    assert green.kwargs["cpu"] is True  # no GPU visible
    assert green.kwargs["compute_summary_stats"] is False  # it would download an encoder


def test_with_one_gpu_the_package_runs_on_it(
    fakes: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "torch", _fake_torch(1))

    model = load_green_model(tmp_path)

    assert FakeGreen.instances[0].kwargs["cpu"] is False
    assert model.description.device == "cuda"


def test_more_than_one_gpu_is_refused(
    fakes: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GREEN's class would start distributed inference, which needs a launcher."""
    monkeypatch.setitem(sys.modules, "torch", _fake_torch(2))

    with pytest.raises(EvaluationError, match="CUDA_VISIBLE_DEVICES"):
        load_green_model(tmp_path)


def test_pairs_go_to_the_package_as_references_then_candidates_in_order(
    fakes: None, tmp_path: Path
) -> None:
    model = load_green_model(tmp_path)

    out = model.judge([("ref one", "cand one"), ("ref two", "cand two")])

    assert FakeGreen.instances[0].calls == [(["ref one", "ref two"], ["cand one", "cand two"])]
    assert out == ["output for ref one / cand one", "output for ref two / cand two"]


def test_the_package_s_progress_goes_to_stderr_not_stdout(
    fakes: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    load_green_model(tmp_path).judge([("r", "c")])

    printed = capsys.readouterr()
    assert "Processing data" not in printed.out
    assert "Processing data" in printed.err


def test_a_wrong_number_of_outputs_is_an_error(
    fakes: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = load_green_model(tmp_path)
    monkeypatch.setattr(
        FakeGreen, "__call__", lambda self, r, h: (None, None, [], None, {"green_analysis": []})
    )

    with pytest.raises(EvaluationError, match="0 outputs for 1"):
        model.judge([("r", "c")])


def test_the_model_is_real_and_says_what_ran_it(fakes: None, tmp_path: Path) -> None:
    description = load_green_model(tmp_path).description

    assert description.simulated is False
    assert "green_score" in description.implementation
    assert "torch 0.0-fake" in description.implementation


def test_no_pairs_need_no_call(fakes: None, tmp_path: Path) -> None:
    assert load_green_model(tmp_path).judge([]) == []
    assert FakeGreen.instances[0].calls == []


# Batch size (decision 0015, amendment 2026-11-21): GREEN's package judges pairs in batches of
# 8; a 20 GB GPU cannot hold that batch, so the adapter can set a smaller one.


def test_by_default_the_package_keeps_its_authors_batch_size_of_8(
    fakes: None, tmp_path: Path
) -> None:
    load_green_model(tmp_path)

    assert FakeGreen.instances[0].batch_size == 8  # type: ignore[attr-defined]


def test_a_smaller_batch_size_is_set_on_the_package_and_recorded(
    fakes: None, tmp_path: Path
) -> None:
    model = load_green_model(tmp_path, batch_size=4)

    assert FakeGreen.instances[0].batch_size == 4  # type: ignore[attr-defined]
    assert "batch size 4" in model.description.implementation


@pytest.mark.parametrize("size", [0, -1])
def test_a_batch_size_below_one_is_refused_before_the_package_loads(
    fakes: None, tmp_path: Path, size: int
) -> None:
    with pytest.raises(EvaluationError, match="batch size"):
        load_green_model(tmp_path, batch_size=size)
    assert FakeGreen.instances == []
