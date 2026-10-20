"""Builds §12.3 log records (per call, per decision, per study) for the tracer."""

from chestxpg.executor.interface import CallLog, StudyInput
from chestxpg.graph.io import graph_sha256
from chestxpg.graph.models import Graph
from chestxpg.state.models import Report, State
from chestxpg.tracing.records import CallRecord, DecisionRecord, StudyRecord, StudyTotals
from chestxpg.tracing.writers import Tracer
from chestxpg.vocab.errors import VocabularyError
from chestxpg.vocab.vocabulary import Vocabulary

# A vocabulary built without file bytes has no hash (decision 0003); logs then say so.
UNHASHED_VOCABULARY = "<unhashed>"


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

    def log_call(self, node_id: str, step: int, call: CallLog) -> None:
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
                call_id=call.call_id,
                template_id=call.template_id,
                template_hash=None,  # template text is unwritten (spec §3.2, §9.4)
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

    def log_study(self, state: State) -> None:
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
