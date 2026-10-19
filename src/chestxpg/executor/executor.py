"""Executor control loop (spec §4.2-4.3, §5.2; decision 0007)."""

from chestxpg.executor._attempt import Attempt
from chestxpg.executor._graph import GraphView
from chestxpg.executor._trace import TraceContext
from chestxpg.executor.interface import (
    Backends,
    ExecutorConfig,
    GraphNotRunnableError,
    NodeRunner,
    NodeRunners,
    StudyInput,
)
from chestxpg.graph.models import Graph, NodeType
from chestxpg.state.models import State
from chestxpg.tracing.writers import Tracer
from chestxpg.vocab.vocabulary import Vocabulary

__all__ = ["Backends", "NodeRunner", "StudyInput", "execute"]

# Node types the control loop runs itself; every other type needs a runner factory.
EXECUTOR_NODE_TYPES = frozenset({NodeType.START, NodeType.END, NodeType.DECIDE})


def execute(
    graph: Graph,
    study: StudyInput,
    *,
    vocabulary: Vocabulary,
    backends: Backends,
    tracer: Tracer,
    runners: NodeRunners | None = None,
    config: ExecutorConfig | None = None,
) -> State:
    """Run one study through `graph`.

    Returns the final State, which holds the report. The §4.3 pseudo-code returns only the
    report; the per-study log (§12.3) needs the final state. `runners` supplies node
    behaviour (7b; tests inject fakes); `config` the run ID and time limit.

    Raises `GraphNotRunnableError` before any call for a graph that cannot run: a
    placeholder budget (decisions 0008, 0009), a missing runner, a condition that does not
    parse. Neither `graph` nor `vocabulary` is changed.
    """
    if runners is None:
        raise NotImplementedError("real node runners are module 7b; pass `runners`")
    config = config or ExecutorConfig()
    view = _runnable(graph, vocabulary, runners)
    trace = TraceContext(
        tracer=tracer, run_id=config.run_id, graph=graph, vocabulary=vocabulary, study=study
    )
    state = Attempt(
        view=view,
        study=study,
        vocabulary=vocabulary,
        backends=backends,
        runners=runners,
        trace=trace,
        attempt=1,
    ).run()
    trace.log_study(state)
    return state


def _runnable(graph: Graph, vocabulary: Vocabulary, runners: NodeRunners) -> GraphView:
    for name in ("max_calls", "reserved_for_guaranteed"):
        if not isinstance(getattr(graph.budget, name), int):
            raise GraphNotRunnableError(
                f"budget.{name} is a placeholder ({getattr(graph.budget, name)!r}); "
                "set it from P0 before running"
            )
    missing = sorted(
        {n.type.value for n in graph.nodes}
        - {t.value for t in EXECUTOR_NODE_TYPES}
        - {t.value for t in runners.factories}
    )
    if missing:
        raise GraphNotRunnableError(f"no runner for node types {missing}")
    return GraphView.build(graph, vocabulary)
