"""Executor control loop (spec §4.2-4.3, §5.2; decision 0007)."""

from chestxpg.enums import FailureCode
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
from chestxpg.state.models import FailureRecord, Report, State
from chestxpg.tracing.errors import TracingError
from chestxpg.tracing.writers import Tracer
from chestxpg.vocab.vocabulary import Vocabulary

__all__ = ["Backends", "NodeRunner", "StudyInput", "execute"]

# Node types the control loop runs itself; every other type needs a runner factory.
EXECUTOR_NODE_TYPES = frozenset({NodeType.START, NodeType.END, NodeType.DECIDE})

# §5.2 "Executor error / timeout: rerun once".
MAX_ATTEMPTS = 2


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
    behaviour; None means `standard_runners(vocabulary)` (decision 0010). `config` sets
    the run ID and time limit.

    A `TracingError` (a refused log record, a state change no step delta can express)
    aborts the run: it is never rerun or recorded as a study failure (decision 0013).

    Raises `GraphNotRunnableError` before any call for a graph that cannot run: a
    placeholder budget (decisions 0008, 0009), a missing runner, a condition that does not
    parse. Neither `graph` nor `vocabulary` is changed.
    """
    if runners is None:
        from chestxpg.executor.runners import standard_runners  # imports this package

        runners = standard_runners(vocabulary)
    config = config or ExecutorConfig()
    view = _runnable(graph, vocabulary, runners)
    trace = TraceContext(
        tracer=tracer, run_id=config.run_id, graph=graph, vocabulary=vocabulary, study=study
    )
    errors: list[str] = []
    state: State | None = None
    started = config.clock()  # wall-clock per study, over every attempt (§6 step 7)
    for number in range(1, MAX_ATTEMPTS + 1):
        attempt = Attempt(
            view=view,
            study=study,
            vocabulary=vocabulary,
            backends=backends,
            runners=runners,
            trace=trace,
            attempt=number,
            config=config,
        )
        try:
            state = attempt.run()
            break
        except TracingError:  # the log would be wrong: abort, never a study outcome (0013)
            raise
        except Exception as e:  # §5.2 executor error / timeout, incl. ConditionError (0006)
            errors.append(f"attempt {number}: {type(e).__name__}: {e}")
            state = attempt.state
    else:
        assert state is not None
        state = _empty_report(state, errors)
        _log_end(trace, attempt, state, config.clock() - started)
        return state
    assert state is not None
    if errors:  # recovered by the rerun: still logged as system_fail (decision 0007)
        state.failures = [
            FailureRecord(
                step=0, node_id=None, code=FailureCode.SYSTEM_FAIL, detail=f"{errors[0]}; rerun"
            ),
            *state.failures,
        ]
    _log_end(trace, attempt, state, config.clock() - started)
    return state


def _log_end(trace: TraceContext, attempt: Attempt, state: State, wall_clock_s: float) -> None:
    """The study_end step record (decision 0013), then the study record."""
    if attempt.sent_state is not None:
        trace.log_study_end(attempt.attempt, attempt.sent_state, state)
    trace.log_study(state, wall_clock_s=wall_clock_s)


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


def _empty_report(state: State, errors: list[str]) -> State:
    """§5.2: after the rerun also failed, an empty report with `system_fail`. The last
    attempt's path and evidence stay for the logs; nothing is written from them."""
    new = state.model_copy(deep=True)
    new.report = Report(text="", version=1)
    new.derived.study_normal = None
    step = len(new.path)
    new.failures = [
        *new.failures,
        *(
            FailureRecord(step=step, node_id=None, code=FailureCode.SYSTEM_FAIL, detail=error)
            for error in errors
        ),
    ]
    return new
