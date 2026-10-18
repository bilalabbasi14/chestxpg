"""Contract tests for log record fields (spec §12.3)."""

from pydantic import BaseModel

from chestxpg.tracing import CallRecord, DecisionRecord, StudyRecord

CALL_FIELDS = {
    "run_id",
    "arm",
    "split",
    "graph_id",
    "graph_hash",
    "vocabulary_hash",
    "study_hash",
    "node_id",
    "step",
    "template_id",
    "template_hash",
    "input_hash",
    "model_id",
    "model_revision",
    "quantisation",
    "decoding_params",
    "seed",
    "raw_output",
    "parsed_output",
    "status",
    "tokens_in",
    "tokens_out",
    "latency_s",
    "gpu_seconds",
}

STUDY_FIELDS = {"final_state", "path", "report_versions", "final_check", "totals"}

DECISION_FIELDS = {
    "decision_node",
    "admissible",
    "guidance_input_hash",
    "advice_text",
    "suggested_action",
    "chosen_action",
    "adherence",
    "discarded",
}


def _fields(model: type[BaseModel]) -> set[str]:
    return set(model.model_fields)


def test_call_record_has_spec_fields() -> None:
    assert _fields(CallRecord) >= CALL_FIELDS


def test_study_record_has_spec_fields() -> None:
    assert _fields(StudyRecord) >= STUDY_FIELDS


def test_decision_record_has_spec_fields() -> None:
    assert _fields(DecisionRecord) >= DECISION_FIELDS
