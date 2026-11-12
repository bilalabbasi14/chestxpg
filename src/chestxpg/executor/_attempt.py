"""One attempt at running a study through a graph: the §4.3 control loop (decision 0007).

The executor owns `state.path`, `state.budget` and `state.failures`; runners write the
rest. Every model call a runner reports through its `NodeContext` is counted and traced.

Step records (decision 0013): a `study_start` when the attempt begins, then one record per
path step, sent when the next node starts or the attempt ends, so a step's record also
holds the executor's bookkeeping after the node's own result.
"""

import hashlib

from chestxpg.backends.types import ControllerContext, GuidanceContext
from chestxpg.conditions import evaluate
from chestxpg.enums import FailureCode, Outcome, RegionStatus
from chestxpg.executor import _decide as d
from chestxpg.executor._graph import GraphView
from chestxpg.executor._trace import TraceContext
from chestxpg.executor.interface import (
    Backends,
    CallLog,
    ExecutorConfig,
    ExecutorError,
    ExecutorTimeout,
    NodeContext,
    NodeRunners,
    StudyInput,
)
from chestxpg.graph.models import AssessRegionNode, Edge, Node, NodeType
from chestxpg.state.models import (
    BudgetUsage,
    FailureRecord,
    ForcedTemplateCause,
    PathStep,
    RegionState,
    State,
)
from chestxpg.state.rules import derive_study_normal, mark_not_assessed
from chestxpg.tracing.records import DecisionRecord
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
        config: ExecutorConfig,
    ) -> None:
        self.view = view
        self.study = study
        self.vocabulary = vocabulary
        self.backends = backends
        self.runners = runners
        self.trace = trace
        self.attempt = attempt
        self.config = config
        self.state = initial_state(view, study)
        self.visits = {node_id: 0 for node_id in view.nodes}
        self._call_counter = 0
        self._terms: list[str] | None = None
        self._decide_reserve = 0  # reserve from the current DECIDE's continuation
        # the state as of the last step record sent; None when the tracer takes none
        self.sent_state: State | None = None
        self._step_pending = False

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
        new.budget = self._charge(node, step, calls)
        call_id = calls[-1].call_id if calls else None
        new.path = [
            *self.state.path,
            PathStep(step=step, node_id=node.id, action=action, call_id=call_id, outcome=outcome),
        ]
        new.failures = [*self.state.failures, *failures]
        self.state = new
        self._step_pending = True

    def _charge(self, node: Node, step: int, calls: list[CallLog]) -> BudgetUsage:
        """Trace `calls` and return the budget with them counted."""
        for call in calls:
            self.trace.log_call(node.id, step, call, attempt=self.attempt)
        used = self.state.budget
        return BudgetUsage(
            calls_used=used.calls_used + len(calls),
            calls_reserved=used.calls_reserved,
            tokens_in=used.tokens_in + sum(c.meta.tokens_in for c in calls),
            tokens_out=used.tokens_out + sum(c.meta.tokens_out for c in calls),
        )

    def _send_step(self) -> None:
        """The committed step's record: every change since the last record sent."""
        if self.sent_state is None or not self._step_pending:
            return
        self._step_pending = False  # not retried if logging it raises
        self.trace.log_node_step(self.attempt, self.sent_state, self.state)
        self.sent_state = self.state.model_copy(deep=True)

    # -- the loop ----------------------------------------------------------------------

    def run(self) -> State:
        if self.trace.step_tracer is not None:
            self.trace.log_study_start(self.attempt, self.state)
            self.sent_state = self.state.model_copy(deep=True)
        try:
            return self._run()
        except BaseException:
            self._send_step()  # a step committed before the failure keeps its record
            raise

    def _run(self) -> State:
        started = self.config.clock()
        node_id = self.view.start
        while True:
            self._send_step()
            self.visits[node_id] += 1
            node = self.view.nodes[node_id]
            if node.type is NodeType.END:
                self._commit(self.state.model_copy(deep=True), node, Outcome.OK, [], [])
                return self._finish()
            if node.type is NodeType.START:
                self._commit(self.state.model_copy(deep=True), node, Outcome.OK, [], [])
                node_id = self.view.next_target(node_id)
            elif node.type is NodeType.DECIDE:
                node_id = self._decide(node)
            elif self.view.cost[node.id] > self.calls_remaining():
                # not enough budget for this node's worst case (§5.2)
                self._commit(
                    self.state.model_copy(deep=True), node, Outcome.BUDGET_EXHAUSTED, [], []
                )
                return self._budget_exhausted()
            else:
                if self._run_node(node) is Outcome.BUDGET_EXHAUSTED:
                    return self._budget_exhausted()
                if not self._side_trips(node, started):
                    return self._budget_exhausted()
                node_id = self._enter_mandatory(self.view.next_target(node.id))
            self._check_time(started)

    def _finish(self) -> State:
        self.state.derived.study_normal = derive_study_normal(self.state, vocab=self.vocabulary)
        self._send_step()
        return self.state

    def _check_time(self, started: float) -> None:
        """Cooperative timeout, checked between nodes (decision 0007 Q5)."""
        limit = self.config.time_limit_s
        if limit is not None:
            elapsed = self.config.clock() - started
            if elapsed > limit:
                raise ExecutorTimeout(f"timeout: {elapsed:.1f}s > {limit:.1f}s")

    def _budget_exhausted(self) -> State:
        """§5.2: before the report, a code template report from the evidence (no calls);
        after it, the run stops with the report it has. The template's own check results
        stay on its report; a failing check keeps the report and is logged
        `final_check_failed` (CC-1; spec v0.7.3 §2.2)."""
        if self.state.report is None:
            written = self.runners.forced_template.write(self.state.model_copy(deep=True))
            step = self._step() - 1
            node_id = self.state.path[-1].node_id
            failing = (
                []
                if written.report is None
                else [name for name, passed in written.report.final_check if passed is False]
            )
            written.path = self.state.path
            written.budget = self.state.budget
            written.failures = [
                *self.state.failures,
                FailureRecord(
                    step=step,
                    node_id=node_id,
                    code=FailureCode.FORCED_TEMPLATE,
                    detail="budget exhausted before the report",
                    cause=ForcedTemplateCause.BUDGET,
                ),
                *(
                    [
                        FailureRecord(
                            step=step,
                            node_id=node_id,
                            code=FailureCode.FINAL_CHECK_FAILED,
                            detail=", ".join(failing),
                        )
                    ]
                    if failing
                    else []
                ),
            ]
            self.state = written
        return self._finish()

    def _run_node(self, node: Node) -> Outcome:
        self.state.budget.calls_reserved = self.view.reserve[node.id]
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
        try:
            new, outcome = runner.run(self.state)
        except BaseException:
            # §4.2: calls the runner made before raising are traced and counted. The node
            # did not complete its step, so no path step is added (decision 0013).
            self.state.budget = self._charge(node, ctx.step, ctx.calls)
            raise
        failures = [
            FailureRecord(
                step=ctx.step,
                node_id=node.id,
                code=code,
                detail=detail,
                cause=ctx.failure_causes.get(index),
            )
            for index, (code, detail) in enumerate(ctx.failures)
        ]
        if outcome in (Outcome.PARSE_FAIL, Outcome.REFUSED):  # after the node's retry
            code = FailureCode(outcome.value)
            failures.append(self._failure(ctx.step, node, code, ""))
        self._commit(new, node, outcome, ctx.calls, failures)
        if outcome is Outcome.ERROR:
            raise ExecutorError(f"node {node.id} returned outcome error")
        if outcome in (Outcome.PARSE_FAIL, Outcome.REFUSED) and isinstance(node, AssessRegionNode):
            # §5.2: all concepts of the question set not_assessed, region not_assessed
            self.state = mark_not_assessed(
                self.state,
                node.covers,
                [self.vocabulary.question_set(r) for r in node.covers],
                FailureCode(outcome.value),
            )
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

    def _side_trips(self, node: Node, started: float) -> bool:
        """Q2: every TRIGGERS edge whose condition holds fires (§4.3), in file order, as a
        side trip; the walk then continues at the node's NEXT target (the triggered nodes
        return there, B1). Conditions are read once, on the state right after `node`, so
        triggers react to that read, not to each other's results. Each trip is subject to
        the revisit cap and the reserve. Returns False if the budget ran out."""
        step = self._step() - 1  # the triggering node's step
        continues_at = self.view.next_target(node.id)
        fired = [e for e in self.view.triggers(node.id) if self._holds(e.source, e.target)]
        for edge in fired:
            if not self._can_enter(edge.target):
                continue
            if not self._affordable(edge.target, continues_at):
                self._floor(node, step, edge.target)
                continue
            self.visits[edge.target] += 1
            self._send_step()
            if self._run_node(self.view.nodes[edge.target]) is Outcome.BUDGET_EXHAUSTED:
                return False
            self._check_time(started)
        return True

    # -- budget --------------------------------------------------------------------------

    def _affordable(self, target: str, continuation: str, overhead: int = 0) -> bool:
        """An optional action fits the non-reserved budget: its worst case (+ the DECIDE
        calls, for an advised action) <= calls remaining - reserve from the continuation."""
        free = self.calls_remaining() - self.view.reserve[continuation]
        return self.view.cost[target] + overhead <= free

    def _floor(self, node: Node, step: int, target: str) -> None:
        """§5.2 `budget_floor` for a triggered check, logged at the triggering node's step
        and naming the refused target. DECIDE logs its own in `_admissible_options`."""
        self.state.failures = [
            *self.state.failures,
            self._failure(
                step,
                node,
                FailureCode.BUDGET_FLOOR,
                f"triggered {target} refused at the reserve",
                targets=[target],
            ),
        ]

    # -- DECIDE (§4.3 two-step) --------------------------------------------------------

    def _admissible_options(self, node: Node, failures: list[FailureRecord]) -> list[Edge]:
        """Optional actions whose condition holds, whose target may be entered and that fit
        the non-reserved budget (§4.3). A revisit of the DECIDE node itself must also stay
        possible, or the loop back from the option could not return."""
        continuation = self.view.continuation(node.id)
        overhead = self.view.cost[node.id]  # guidance + controller (0009: DECIDE = 2)
        admissible: list[Edge] = []
        refused: list[str] = []
        for e in self.view.options(node.id):
            if not (
                self._holds(e.source, e.target)
                and self._can_enter(e.target)
                and self._can_enter(node.id)
            ):
                continue
            if self._affordable(e.target, continuation, overhead):
                admissible.append(e)
            else:
                refused.append(e.target)
        if refused:  # one record per DECIDE visit, naming every refused option (§5.2)
            failures.append(
                self._failure(
                    self._step(),
                    node,
                    FailureCode.BUDGET_FLOOR,
                    f"refused at the reserve: {refused}",
                    targets=refused,
                )
            )
        return admissible

    def _controller_budget(self, node: Node) -> int:
        """§5.1 "State -> controller: budget": the calls not held for guaranteed steps, after
        this DECIDE node's own guidance and controller calls (v0.7.1 CC-6). Admission counts
        the same calls as its overhead (`_admissible_options`)."""
        return self.calls_remaining() - self._decide_reserve - self.view.cost[node.id]

    def _decide(self, node: Node) -> str:
        step = self._step()
        failures: list[FailureRecord] = []
        self._decide_reserve = self.view.reserve[self.view.continuation(node.id)]
        self.state.budget.calls_reserved = self._decide_reserve
        options = self._admissible_options(node, failures)
        admissible = [e.target for e in options] + [d.PROCEED]
        calls: list[CallLog] = []
        if len(admissible) == 1:  # only `proceed`: no guidance, no controller (§4.3)
            chosen, advice_raw, suggested, discarded, input_hash = d.PROCEED, "", None, False, None
        else:
            chosen, advice_raw, suggested, discarded, input_hash = self._two_step(
                node, step, admissible, calls, failures
            )
        adherence = None if suggested is None else chosen == suggested
        self.trace.log_decision(
            DecisionRecord(
                run_id=self.trace.run_id,
                study_hash=self.study.study_id,
                step=step,
                attempt=self.attempt,
                decision_node=node.id,
                admissible=admissible,
                guidance_input_hash=input_hash,
                advice_text=advice_raw,
                suggested_action=suggested,
                chosen_action=chosen,
                adherence=adherence,
                discarded=discarded,
            )
        )
        self._commit(
            self.state.model_copy(deep=True), node, Outcome.OK, calls, failures, action=chosen
        )
        if chosen == d.PROCEED:
            return self._enter_mandatory(self.view.continuation(node.id))
        return chosen

    def _two_step(
        self,
        node: Node,
        step: int,
        admissible: list[str],
        calls: list[CallLog],
        failures: list[FailureRecord],
    ) -> tuple[str, str, str | None, bool, str]:
        """Guidance LLM on the 2-hop subgraph, then the controller (PG two-step)."""
        summary = d.state_summary(self.state)
        # §4.3: the advice length cap applies to the guidance call only
        g_decoding = d.DECODING.model_copy(
            update={"max_new_tokens": self.config.advice_max_new_tokens}
        )
        g_ctx = GuidanceContext(
            call_id=self.new_call_id(),
            template_id=d.GUIDANCE_TEMPLATE_ID,
            current_node=node.id,  # not on the path until it decides (decision 0017)
            state_summary=summary,
            recent_steps=self.state.path[-3:],  # w = 3 (§4.3)
            subgraph_hops=self.view.subgraph_hops(node.id),  # h = 2
            decoding=g_decoding,
        )
        input_hash = _hash(g_ctx.model_dump_json())
        try:
            g_resp = self.backends.guidance.generate(g_ctx)
            advice_raw = g_resp.advice_text
            calls.append(
                CallLog(
                    g_ctx.call_id, d.GUIDANCE_TEMPLATE_ID, input_hash, advice_raw, None, g_resp.meta
                )
            )
        except Exception as e:  # §5.2: guidance call fails -> empty advice
            advice_raw = ""
            calls.append(
                CallLog(
                    g_ctx.call_id,
                    d.GUIDANCE_TEMPLATE_ID,
                    input_hash,
                    "",
                    None,
                    d.FAILED_CALL_META.model_copy(update={"decoding": g_decoding}),
                    Outcome.ERROR,
                )
            )
            failures.append(self._failure(step, node, FailureCode.GUIDANCE_FAIL, repr(e)))

        suggested = d.suggested_action(advice_raw)
        discarded = bool(advice_raw) and d.asserts_finding(advice_raw, self._finding_terms())
        advice = advice_raw
        if discarded:  # §4.3: advice asserting a finding is logged and discarded
            advice, suggested = "", None
            failures.append(self._failure(step, node, FailureCode.ADVICE_DISCARDED, ""))

        c_ctx = ControllerContext(
            call_id=self.new_call_id(),
            template_id=d.CONTROLLER_TEMPLATE_ID,
            state_summary=summary,
            advice=advice,
            calls_remaining=max(self._controller_budget(node), 0),
            decoding=d.DECODING,
        )
        c_hash = _hash(c_ctx.model_dump_json() + repr(admissible))
        try:
            c_resp = self.backends.controller.choose(c_ctx, admissible)
            action: str | None = c_resp.action
            calls.append(
                CallLog(
                    c_ctx.call_id,
                    d.CONTROLLER_TEMPLATE_ID,
                    c_hash,
                    # the model's raw reply when the backend gives it (§12.3), else the action
                    c_resp.raw_output if c_resp.raw_output is not None else c_resp.action,
                    {"action": c_resp.action, "reason": c_resp.reason},
                    c_resp.meta,
                )
            )
        except Exception as e:  # treated like an inadmissible choice
            action = None
            calls.append(
                CallLog(
                    c_ctx.call_id,
                    d.CONTROLLER_TEMPLATE_ID,
                    c_hash,
                    "",
                    None,
                    d.FAILED_CALL_META,
                    Outcome.ERROR,
                )
            )
            failures.append(
                self._failure(step, node, FailureCode.INVALID_CHOICE, f"controller error: {e!r}")
            )
        if action is not None and action not in admissible:  # §5.2: treated as proceed
            failures.append(
                self._failure(step, node, FailureCode.INVALID_CHOICE, f"inadmissible {action!r}")
            )
        chosen = action if action in admissible else d.PROCEED
        return chosen, advice_raw, suggested, discarded, input_hash

    def _finding_terms(self) -> list[str]:
        if self._terms is None:
            self._terms = d.finding_terms(self.vocabulary)
        return self._terms

    @staticmethod
    def _failure(
        step: int, node: Node, code: FailureCode, detail: str, targets: list[str] | None = None
    ) -> FailureRecord:
        return FailureRecord(
            step=step, node_id=node.id, code=code, detail=detail, targets=targets or []
        )


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
