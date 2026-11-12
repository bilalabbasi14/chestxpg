"""Executor interface types: the Phase 0 contract and what node runners get from the
executor (spec §4.2 node contract; decision 0007).

Node behaviour lives in runners (7b). The executor owns the control loop, the budget and
the logs: a runner makes its model calls through `ctx.backends` and reports each one with
`ctx.log_call`, so that every call (incl. parse retries) is counted and traced.
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from chestxpg.backends.protocols import VLM, Classifier, Controller, GuidanceLLM, TextLLM
from chestxpg.backends.types import CallMeta
from chestxpg.enums import Arm, FailureCode, Outcome, Split
from chestxpg.graph.models import Graph, Node, NodeType
from chestxpg.state.models import State
from chestxpg.vocab.vocabulary import Vocabulary


class NodeRunner(Protocol):
    """Node contract (spec §4.2): reads only its declared inputs, writes only its declared
    fields and logs every model call."""

    def run(self, state: State) -> tuple[State, Outcome]: ...


class StudyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    study_id: str  # hashed
    split: Split
    arm: Arm
    run: int | None = Field(default=None, ge=1)  # evolution run r; set iff arm is F
    image_ref: str  # file hash

    @model_validator(mode="after")
    def _check_run(self) -> Self:
        if (self.arm is Arm.F) != (self.run is not None):
            raise ValueError("run is required for, and only for, arm F")
        return self


@dataclass(frozen=True)
class Backends:
    vlm: VLM
    guidance: GuidanceLLM
    controller: Controller
    classifier: Classifier
    text_llm: TextLLM


class ExecutorError(RuntimeError):
    """A failure of the run itself (§5.2 "Executor error / timeout"): the study is rerun
    once, then gets an empty report with `system_fail`."""


class ExecutorTimeout(ExecutorError):
    """The study exceeded `ExecutorConfig.time_limit_s` (checked between nodes)."""


class GraphNotRunnableError(ValueError):
    """The graph cannot be run at all (e.g. a placeholder budget); raised before any call."""


@dataclass
class CallLog:
    """One model call reported by a runner (fields of the §12.3 per-call log it knows)."""

    call_id: str
    template_id: str
    input_hash: str
    raw_output: str
    parsed_output: dict[str, Any] | None
    meta: CallMeta
    status: Outcome = Outcome.OK


class NodeContext:
    """Per-visit context given to a runner factory. Built by the executor."""

    def __init__(
        self,
        *,
        node: Node,
        graph: Graph,
        vocabulary: Vocabulary,
        backends: Backends,
        study: StudyInput,
        step: int,
        calls_remaining: int,
        new_call_id: Callable[[], str],
    ) -> None:
        self.node = node
        self.graph = graph
        self.vocabulary = vocabulary
        self.backends = backends
        self.study = study
        self.step = step
        self._calls_remaining = calls_remaining
        self._new_call_id = new_call_id
        self.calls: list[CallLog] = []
        self.failures: list[tuple[FailureCode, str]] = []
        self.failure_causes: dict[int, str] = {}  # index in `failures` -> cause (0011)

    def new_call_id(self) -> str:
        """A fresh, deterministic call ID for the next model call."""
        return self._new_call_id()

    def log_call(
        self,
        *,
        call_id: str,
        template_id: str,
        input_hash: str,
        raw_output: str,
        parsed_output: dict[str, Any] | None,
        meta: CallMeta,
        status: Outcome = Outcome.OK,
    ) -> None:
        """Report one model call; it counts against the budget and is traced."""
        self.calls.append(
            CallLog(
                call_id=call_id,
                template_id=template_id,
                input_hash=input_hash,
                raw_output=raw_output,
                parsed_output=parsed_output,
                meta=meta,
                status=status,
            )
        )

    def report_failure(
        self, code: FailureCode, detail: str = "", *, cause: str | None = None
    ) -> None:
        """Record a §5.2 failure handled inside the node (e.g. `concept_unmapped`).
        `cause` is the `ForcedTemplateCause` of a `forced_template` (decision 0011)."""
        if cause is not None:
            self.failure_causes[len(self.failures)] = cause
        self.failures.append((code, detail))

    def calls_remaining(self) -> int:
        """Calls left under the cap before this node runs (`max_calls - calls_used`)."""
        return self._calls_remaining


RunnerFactory = Callable[[NodeContext], NodeRunner]


class ForcedTemplate(Protocol):
    """§5.2 "Budget exhausted before report": code template report from the evidence, the
    same rendering as GENERATE_REPORT (spec v0.7.3 W-1). No model calls. The standard one is
    in `executor.runners`."""

    def write(self, state: State) -> State: ...


@dataclass(frozen=True)
class NodeRunners:
    """Runner factories by node type, and the forced-template writer. The executor itself
    handles START, END and DECIDE; every other node type in the graph needs a factory."""

    factories: Mapping[NodeType, RunnerFactory]
    forced_template: ForcedTemplate


# DRAFT(spec§20#26): advice cap 120 tokens
ADVICE_MAX_NEW_TOKENS = 120


@dataclass(frozen=True)
class ExecutorConfig:
    """Run settings (decision 0007). `clock` (seconds, monotonic) times the timeout and the
    per-study wall-clock time; it is injectable so both are testable.
    `advice_max_new_tokens`: the guidance LLM's `max_new_tokens`, the advice length cap
    (§4.3)."""

    run_id: str = "run"
    time_limit_s: float | None = None
    clock: Callable[[], float] = field(default=time.monotonic)
    advice_max_new_tokens: int = ADVICE_MAX_NEW_TOKENS
