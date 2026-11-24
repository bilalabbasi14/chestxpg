"""Executor: node contract, transitions, failure handling, budget (spec §4.2-4.3, §5.2).

`PROCEED` is the DECIDE action that always exists; the controller's template describes it
(decision 0017)."""

from chestxpg.enums import FailureCode, Outcome
from chestxpg.executor._decide import PROCEED, asserts_finding, finding_terms, suggested_action
from chestxpg.executor._graph import reserve_at_start
from chestxpg.executor.executor import execute
from chestxpg.executor.interface import (
    Backends,
    CallLog,
    ExecutorConfig,
    ExecutorError,
    ExecutorTimeout,
    ForcedTemplate,
    GraphNotRunnableError,
    NodeContext,
    NodeRunner,
    NodeRunners,
    RunnerFactory,
    StudyInput,
)

__all__ = [
    "PROCEED",
    "Backends",
    "CallLog",
    "ExecutorConfig",
    "ExecutorError",
    "ExecutorTimeout",
    "FailureCode",
    "ForcedTemplate",
    "GraphNotRunnableError",
    "NodeContext",
    "NodeRunner",
    "NodeRunners",
    "Outcome",
    "RunnerFactory",
    "StudyInput",
    "asserts_finding",
    "execute",
    "finding_terms",
    "reserve_at_start",
    "suggested_action",
]
