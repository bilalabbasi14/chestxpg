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
from chestxpg.conditions import Condition, evaluate, parse
from chestxpg.executor import execute
from chestxpg.graph import GraphRegistry, load_graph, save_graph
from chestxpg.tracing import JsonlTracer, JsonlWriter
from chestxpg.validation import ValidationResult, validate
from chestxpg.viz import render
from chestxpg.vocab import Vocabulary, load_vocabulary

X: Any = object()
PATH = Path("unused")

STUBS: dict[str, Callable[[], object]] = {
    # vocab
    "vocab.load_vocabulary": lambda: load_vocabulary(PATH),
    "vocab.Vocabulary.sha256": lambda: Vocabulary({}).sha256,
    "vocab.Vocabulary.region_ids": lambda: Vocabulary({}).region_ids(),
    "vocab.Vocabulary.concept": lambda: Vocabulary({}).concept("C"),
    "vocab.Vocabulary.active_concept_ids": lambda: Vocabulary({}).active_concept_ids(),
    "vocab.Vocabulary.question_set": lambda: Vocabulary({}).question_set("r"),
    "vocab.Vocabulary.region_output_schema": lambda: Vocabulary({}).region_output_schema(["r"]),
    # graph
    "graph.load_graph": lambda: load_graph(PATH),
    "graph.save_graph": lambda: save_graph(X, PATH),
    "graph.GraphRegistry.get": lambda: GraphRegistry(PATH).get("g"),
    "graph.GraphRegistry.add": lambda: GraphRegistry(PATH).add(X),
    "graph.GraphRegistry.ids": lambda: GraphRegistry(PATH).ids(),
    # conditions
    "conditions.parse": lambda: parse("x", X),
    "conditions.evaluate": lambda: evaluate(Condition(source="x"), X, budget=X),
    # validation
    "validation.validate": lambda: validate(X, X, frozenset()),
    "validation.ValidationResult.ok": lambda: ValidationResult(failed=[]).ok,
    # executor
    "executor.execute": lambda: execute(X, X, vocabulary=X, backends=X, tracer=X),
    # backends
    "backends.StubVLM.query": lambda: StubVLM().query(X),
    "backends.StubGuidanceLLM.generate": lambda: StubGuidanceLLM().generate(X),
    "backends.StubController.choose": lambda: StubController().choose(X, X),
    "backends.StubClassifier.predict": lambda: StubClassifier().predict(X),
    "backends.StubTextLLM.generate": lambda: StubTextLLM().generate(X),
    # tracing
    "tracing.JsonlWriter.write": lambda: JsonlWriter(PATH).write(X),
    "tracing.JsonlWriter.close": lambda: JsonlWriter(PATH).close(),
    "tracing.JsonlTracer.log_call": lambda: JsonlTracer(PATH).log_call(X),
    "tracing.JsonlTracer.log_study": lambda: JsonlTracer(PATH).log_study(X),
    "tracing.JsonlTracer.log_decision": lambda: JsonlTracer(PATH).log_decision(X),
    "tracing.JsonlTracer.close": lambda: JsonlTracer(PATH).close(),
    # viz
    "viz.render": lambda: render(X),
}


@pytest.mark.parametrize("call", STUBS.values(), ids=STUBS.keys())
def test_stub_raises_not_implemented(call: Callable[[], object]) -> None:
    with pytest.raises(NotImplementedError):
        call()
