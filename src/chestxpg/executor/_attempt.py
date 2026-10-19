"""One attempt at running a study through a graph: the §4.3 control loop (decision 0007).

The executor owns `state.path`, `state.budget` and `state.failures`; runners write the
rest. Every model call a runner reports through its `NodeContext` is counted and traced.
"""

from chestxpg.conditions import evaluate
from chestxpg.enums import Outcome, RegionStatus
from chestxpg.executor._graph import PROCEED, GraphView
from chestxpg.executor._trace import TraceContext
from chestxpg.executor.interface import (
    Backends,
    CallLog,
    ExecutorError,
    NodeContext,
    NodeRunners,
    StudyInput,
)
from chestxpg.graph.models import Node, NodeType
from chestxpg.state.models import BudgetUsage, FailureRecord, PathStep, RegionState, State
from chestxpg.state.rules import derive_study_normal
from chestxpg.vocab.vocabulary import Vocabulary


def initial_state(view: GraphView, study: StudyInput) -> State:
    """Every coverage-list region `pending` before any condition is evaluated (0006)."""
    graph = view.graph
    return State(
        study_id=study.study_id,
        split=study.split,
        arm=study.arm,
        run=study.run,
        graph_id=graph.graph_id,
        vocabulary_version=graph.vocabulary_version,
        image_ref=study.image_ref,
        regions={r: RegionState(status=RegionStatus.PENDING) for r in graph.coverage_list},
    )


class Attempt:
    def __init__(
        self,
        *,
        view: GraphView,
        study: StudyInput,
        vocabulary: Vocabulary,
        backends: Backends,
        runners: NodeRunners,
        trace: TraceContext,
        attempt: int,
    ) -> None:
        self.view = view
        self.study = study
        self.vocabulary = vocabulary
        self.backends = backends
        self.runners = runners
        self.trace = trace
        self.attempt = attempt
        self.state = initial_state(view, study)
        self.visits = {node_id: 0 for node_id in view.nodes}
        self._call_counter = 0

    # -- bookkeeping -------------------------------------------------------------------

    @property
    def cap(self) -> int:
        cap = self.view.graph.budget.max_calls
        assert isinstance(cap, int)  # placeholders are refused before any attempt
        return cap

    def calls_remaining(self) -> int:
        return self.cap - self.state.budget.calls_used

    def new_call_id(self) -> str:
        self._call_counter += 1
        return f"{self.study.study_id}:a{self.attempt}:c{self._call_counter}"

    def _step(self) -> int:
        return len(self.state.path)

    def _commit(
        self,
        new: State,
        node: Node,
        outcome: Outcome,
        calls: list[CallLog],
        failures: list[FailureRecord],
        action: str | None = None,
    ) -> None:
        """Account the calls, append the path step and failures; the executor's fields
        (path, budget, failures) always overwrite whatever a runner returned."""
        step = self._step()
        for call in calls:
            self.trace.log_call(node.id, step, call)
        used = self.state.budget
        new.budget = BudgetUsage(
            calls_used=used.calls_used + len(calls),
            calls_reserved=used.calls_reserved,
            tokens_in=used.tokens_in + sum(c.meta.tokens_in for c in calls),
            tokens_out=used.tokens_out + sum(c.meta.tokens_out for c in calls),
        )
        call_id = calls[-1].call_id if calls else None
        new.path = [
            *self.state.path,
            PathStep(step=step, node_id=node.id, action=action, call_id=call_id, outcome=outcome),
        ]
        new.failures = [*self.state.failures, *failures]
        self.state = new

    # -- the loop ----------------------------------------------------------------------

    def run(self) -> State:
        node_id = self.view.start
        while True:
            self.visits[node_id] += 1
            node = self.view.nodes[node_id]
            if node.type is NodeType.END:
                self._commit(self.state.model_copy(deep=True), node, Outcome.OK, [], [])
                self.state.derived.study_normal = derive_study_normal(
                    self.state, vocab=self.vocabulary
                )
                return self.state
            if node.type is NodeType.START:
                self._commit(self.state.model_copy(deep=True), node, Outcome.OK, [], [])
                node_id = self.view.next_target(node_id)
            elif node.type is NodeType.DECIDE:
                node_id = self._decide(node)
            else:
                self._run_node(node)
                node_id = self._after(node)

    def _run_node(self, node: Node) -> Outcome:
        ctx = NodeContext(
            node=node,
            graph=self.view.graph,
            vocabulary=self.vocabulary,
            backends=self.backends,
            study=self.study,
            step=self._step(),
            calls_remaining=self.calls_remaining(),
            new_call_id=self.new_call_id,
        )
        runner = self.runners.factories[node.type](ctx)
        new, outcome = runner.run(self.state)
        failures = [
            FailureRecord(step=ctx.step, node_id=node.id, code=code, detail=detail)
            for code, detail in ctx.failures
        ]
        self._commit(new, node, outcome, ctx.calls, failures)
        if outcome is Outcome.ERROR:
            raise ExecutorError(f"node {node.id} returned outcome error")
        return outcome

    # -- transitions ---------------------------------------------------------------------

    def _can_enter(self, node_id: str) -> bool:
        return self.visits[node_id] < self.view.max_visits

    def _enter_mandatory(self, node_id: str) -> str:
        if not self._can_enter(node_id):
            raise ExecutorError(f"revisit cap exceeded entering {node_id}")
        return node_id

    def _holds(self, source: str, target: str) -> bool:
        condition = self.view.conditions.get((source, target))
        if condition is None:
            return True
        return evaluate(condition, self.state, budget=self.view.graph.budget)

    def _after(self, node: Node) -> str:
        """Next node after a non-DECIDE node: the first TRIGGERS edge in file order whose
        condition holds and whose target may be entered (Q2), else the NEXT edge."""
        for edge in self.view.triggers(node.id):
            if self._holds(edge.source, edge.target) and self._can_enter(edge.target):
                return edge.target
        return self._enter_mandatory(self.view.next_target(node.id))

    def _decide(self, node: Node) -> str:
        """DECIDE without guidance yet: always `proceed`."""
        self._commit(self.state.model_copy(deep=True), node, Outcome.OK, [], [], action=PROCEED)
        return self._enter_mandatory(self.view.continuation(node.id))
