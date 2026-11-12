"""Scripted node runners (node behaviour is 7b; these only drive the control loop).

Each visit of a node runs one `Visit` script: how many model calls it reports, the evidence
it adds, failures it reports, the outcome it returns, or an exception it raises (after
reporting `calls_before_raise` calls). Defaults:
ASSESS_REGION marks its covered regions assessed; GENERATE_REPORT writes a report, without
a call (spec v0.7.3 W-1); every model-calling node reports one call (PROBE: k).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from chestxpg.backends.scripted import meta
from chestxpg.enums import FailureCode, Outcome, RegionStatus
from chestxpg.executor import NodeContext, NodeRunners
from chestxpg.graph import AssessRegionNode, NodeType, ProbeNode
from chestxpg.state import (
    EvidenceEntry,
    FinalCheckResult,
    RegionState,
    Report,
    ReportSource,
    State,
)

MODEL_CALLING = {
    NodeType.QUALITY_CHECK,
    NodeType.ASSESS_REGION,
    NodeType.ZOOM,
    NodeType.SECOND_READ,
    NodeType.PROBE,
    NodeType.VERIFY_EVIDENCE,
    NodeType.FINAL_CHECK,
}
RUNNER_TYPES = [t for t in NodeType if t not in (NodeType.START, NodeType.END, NodeType.DECIDE)]


@dataclass
class Visit:
    calls: int | None = None  # None = the node type's default
    evidence: list[EvidenceEntry] = field(default_factory=list)
    failures: list[FailureCode] = field(default_factory=list)
    outcome: Outcome = Outcome.OK
    raises: Exception | None = None
    calls_before_raise: int = 0  # calls reported before `raises` is raised
    drop_regions: bool = False  # wipe state.regions (to provoke region_not_in_state)


class FakeForcedTemplate:
    """Writes a fixed report; `final_check` is what its check of that report recorded."""

    def __init__(self) -> None:
        self.calls = 0
        self.final_check = FinalCheckResult()

    def write(self, state: State) -> State:
        self.calls += 1
        new = state.model_copy(deep=True)
        new.report = Report(
            text="forced template report",
            version=1,
            final_check=self.final_check,
            source=ReportSource.TEMPLATE,
        )
        return new


class ScriptedRunners:
    """`scripts[node_id]` is a list of `Visit`s, one per visit (the last one repeats)."""

    def __init__(self, scripts: dict[str, Sequence[Visit]] | None = None) -> None:
        self.scripts = {k: list(v) for k, v in (scripts or {}).items()}
        self.visits: list[str] = []
        self.seen_states: list[State] = []
        self.contexts: list[NodeContext] = []
        self.forced_template = FakeForcedTemplate()

    def registry(self, types: Sequence[NodeType] = RUNNER_TYPES) -> NodeRunners:
        return NodeRunners(
            factories={t: self._factory for t in types}, forced_template=self.forced_template
        )

    def visit_count(self, node_id: str) -> int:
        return self.visits.count(node_id)

    def _factory(self, ctx: NodeContext) -> "_Runner":
        return _Runner(self, ctx)


class _Runner:
    def __init__(self, owner: ScriptedRunners, ctx: NodeContext) -> None:
        self.owner = owner
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        node = self.ctx.node
        owner = self.owner
        owner.visits.append(node.id)
        owner.seen_states.append(state.model_copy(deep=True))
        owner.contexts.append(self.ctx)
        script = owner.scripts.get(node.id, [Visit()])
        visit = script[min(owner.visit_count(node.id), len(script)) - 1]
        if visit.raises is not None:
            self._log_calls(visit.calls_before_raise, Outcome.OK)
            raise visit.raises

        n_calls = visit.calls
        if n_calls is None:
            n_calls = node.k if isinstance(node, ProbeNode) else int(node.type in MODEL_CALLING)
        self._log_calls(n_calls, visit.outcome)
        for code in visit.failures:
            self.ctx.report_failure(code, f"scripted at {node.id}")

        new = state.model_copy(deep=True)
        new.evidence = [*new.evidence, *visit.evidence]
        if visit.drop_regions:
            new.regions = {}
        if visit.outcome is Outcome.OK and isinstance(node, AssessRegionNode):
            new.regions = {
                **new.regions,
                **{
                    r: RegionState(status=RegionStatus.ASSESSED, queried_concepts=[])
                    for r in node.covers
                },
            }
        if node.type is NodeType.GENERATE_REPORT and visit.outcome is Outcome.OK:
            new.report = Report(text="fake report", version=1)
        return new, visit.outcome

    def _log_calls(self, n_calls: int, last_status: Outcome) -> None:
        node = self.ctx.node
        for i in range(n_calls):
            self.ctx.log_call(
                call_id=self.ctx.new_call_id(),
                template_id=f"fake:{node.id}",
                input_hash=f"in-{node.id}-{i}",
                raw_output="{}",
                parsed_output={},
                meta=meta(),
                status=last_status if i == n_calls - 1 else Outcome.OK,
            )
