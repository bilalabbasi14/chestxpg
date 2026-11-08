"""Builds §12.3 log records (per call, per decision, per study) for the tracer, and the
per-step records (decision 0013) for a tracer that takes them."""

from chestxpg.executor.interface import CallLog, StudyInput
from chestxpg.graph.io import graph_sha256
from chestxpg.graph.models import Graph
from chestxpg.state.models import Report, State
from chestxpg.tracing.deltas import StateDelta, diff_states
from chestxpg.tracing.errors import TracingError
from chestxpg.tracing.records import (
    UNHASHED_VOCABULARY,
    CallRecord,
    DecisionRecord,
    StepKind,
    StepRecord,
    StudyRecord,
    StudyTotals,
)
from chestxpg.tracing.writers import StepTracer, Tracer
from chestxpg.vocab.errors import VocabularyError
from chestxpg.vocab.vocabulary import Vocabulary

__all__ = ["UNHASHED_VOCABULARY", "TraceContext"]


class TraceContext:
    """Study-level log fields plus running totals over every attempt of the study."""

    def __init__(
        self,
        *,
        tracer: Tracer,
        run_id: str,
        graph: Graph,
        vocabulary: Vocabulary,
        study: StudyInput,
    ) -> None:
        self.tracer = tracer
        self.run_id = run_id
        self.graph = graph
        self.study = study
        self.graph_hash = graph_sha256(graph)
        try:
            self.vocabulary_hash = vocabulary.sha256
        except VocabularyError:
            self.vocabulary_hash = UNHASHED_VOCABULARY
        self.calls: list[CallLog] = []
        # Step records go only to a tracer with the optional `log_step` (decision 0013);
        # otherwise no deltas are computed.
        self.step_tracer = tracer if isinstance(tracer, StepTracer) else None

    def log_call(self, node_id: str, step: int, call: CallLog, *, attempt: int) -> None:
        self.calls.append(call)
        meta = call.meta
        self.tracer.log_call(
            CallRecord(
                run_id=self.run_id,
                arm=self.study.arm,
                split=self.study.split,
                graph_id=self.graph.graph_id,
                graph_hash=self.graph_hash,
                vocabulary_hash=self.vocabulary_hash,
                study_hash=self.study.study_id,
                node_id=node_id,
                step=step,
                attempt=attempt,
                call_id=call.call_id,
                template_id=call.template_id,
                template_hash=meta.template_hash,  # None while template text is unwritten
                input_hash=call.input_hash,
                model_id=meta.model_id,
                model_revision=meta.model_revision,
                quantisation=meta.quantisation,
                decoding_params=meta.decoding,
                seed=meta.decoding.seed,
                raw_output=call.raw_output,
                parsed_output=call.parsed_output,
                status=call.status,
                tokens_in=meta.tokens_in,
                tokens_out=meta.tokens_out,
                latency_s=meta.latency_s,
                gpu_seconds=meta.gpu_seconds,
            )
        )

    def log_decision(self, record: DecisionRecord) -> None:
        self.tracer.log_decision(record)

    def log_study_start(self, attempt: int, state: State) -> None:
        self._log_step(
            attempt,
            StepKind.STUDY_START,
            StateDelta(budget=state.budget.model_copy()),
            state,
            initial_state=state.model_copy(deep=True),
        )

    def log_node_step(self, attempt: int, before: State, after: State) -> None:
        """One executed step: `after` has exactly one more path step than `before`."""
        where = f"step {after.path[-1].step}, node {after.path[-1].node_id}"
        self._log_step(attempt, StepKind.NODE, self._diff(attempt, where, before, after), after)

    def log_study_end(self, attempt: int, before: State, after: State) -> None:
        """The changes after the final attempt's last step record (§5.2: the rerun's
        system_fail, the empty report, what a failing node changed)."""
        where = f"study_end after step {len(after.path) - 1}"
        delta = self._diff(attempt, where, before, after)
        self._log_step(attempt, StepKind.STUDY_END, delta, after)

    def _diff(self, attempt: int, where: str, before: State, after: State) -> StateDelta:
        """The step's delta; a change no delta can express names the study, attempt, step
        and node."""
        try:
            return diff_states(before, after)
        except TracingError as e:
            raise TracingError(
                e.code, f"study {self.study.study_id}, attempt {attempt}, {where}: {e.message}"
            ) from None

    def _log_step(
        self,
        attempt: int,
        kind: StepKind,
        delta: StateDelta,
        after: State,
        initial_state: State | None = None,
    ) -> None:
        if self.step_tracer is None:
            return
        cap = self.graph.budget.max_calls
        assert isinstance(cap, int)  # placeholders are refused before any attempt
        path_step = delta.path_step
        self.step_tracer.log_step(
            StepRecord(
                run_id=self.run_id,
                study_hash=self.study.study_id,
                attempt=attempt,
                kind=kind,
                step=path_step.step if path_step is not None else len(after.path),
                node_id=path_step.node_id if path_step is not None else None,
                outcome=path_step.outcome if path_step is not None else None,
                calls_used=after.budget.calls_used,
                budget_remaining=cap - after.budget.calls_used,
                delta=delta,
                initial_state=initial_state,
            )
        )

    def log_study(self, state: State, *, wall_clock_s: float) -> None:
        gpu = [c.meta.gpu_seconds for c in self.calls]
        self.tracer.log_study(
            StudyRecord(
                run_id=self.run_id,
                study_hash=self.study.study_id,
                arm=self.study.arm,
                split=self.study.split,
                graph_id=self.graph.graph_id,
                final_state=state,
                path=state.path,
                report_versions=_report_versions(state),
                final_check=state.report.final_check if state.report is not None else None,
                totals=StudyTotals(
                    calls=len(self.calls),
                    tokens_in=sum(c.meta.tokens_in for c in self.calls),
                    tokens_out=sum(c.meta.tokens_out for c in self.calls),
                    latency_s=sum(c.meta.latency_s for c in self.calls),
                    gpu_seconds=None if None in gpu else sum(g for g in gpu if g is not None),
                    wall_clock_s=wall_clock_s,
                ),
            )
        )


def _report_versions(state: State) -> list[Report]:
    """Every report version (§12.3), in order; the final report is appended when a path set
    it without recording a version (e.g. the empty report after `system_fail`, §5.2)."""
    versions = list(state.report_versions)
    if state.report is not None and (not versions or versions[-1] != state.report):
        versions.append(state.report)
    return versions
