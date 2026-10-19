"""Executor control loop (spec §4.2-4.3, §5.2; decision 0007)."""

from chestxpg.executor.interface import (
    Backends,
    ExecutorConfig,
    NodeRunner,
    NodeRunners,
    StudyInput,
)
from chestxpg.graph.models import Graph
from chestxpg.state.models import State
from chestxpg.tracing.writers import Tracer
from chestxpg.vocab.vocabulary import Vocabulary

__all__ = ["Backends", "NodeRunner", "StudyInput", "execute"]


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
    """
    raise NotImplementedError
