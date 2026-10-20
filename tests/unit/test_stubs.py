"""Every public function and method of the Phase 0 interfaces raises NotImplementedError.

Arguments are sentinels: the stubs must raise before they look at their inputs.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from chestxpg.backends import (
    StubClassifier,
    StubController,
    StubGuidanceLLM,
    StubTextLLM,
    StubVLM,
)
from chestxpg.viz import render

X: Any = object()
PATH = Path("unused")

STUBS: dict[str, Callable[[], object]] = {
    # backends
    "backends.StubVLM.query": lambda: StubVLM().query(X),
    "backends.StubGuidanceLLM.generate": lambda: StubGuidanceLLM().generate(X),
    "backends.StubController.choose": lambda: StubController().choose(X, X),
    "backends.StubClassifier.predict": lambda: StubClassifier().predict(X),
    "backends.StubTextLLM.generate": lambda: StubTextLLM().generate(X),
    # viz
    "viz.render": lambda: render(X),
}


@pytest.mark.parametrize("call", STUBS.values(), ids=STUBS.keys())
def test_stub_raises_not_implemented(call: Callable[[], object]) -> None:
    with pytest.raises(NotImplementedError):
        call()
