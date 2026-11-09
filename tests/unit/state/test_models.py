"""Contract tests for the state and evidence models (spec §4.1, §4.5)."""

from typing import Any

import pytest
from pydantic import ValidationError

from chestxpg.enums import Arm, Assertion, FailureCode, RegionStatus, Side, Split, Zone
from chestxpg.state import OTHER_CONCEPT_ID
from chestxpg.state.models import (
    EvidenceEntry,
    FailureRecord,
    RegionState,
    Report,
    ReportSentence,
    SentenceKind,
    State,
    Support,
    SupportSource,
)

# Neutral IDs: the models do not check concepts or regions against a vocabulary.
CONCEPT = "CONCEPT_A"
REGION = "region_a"


def _entry(**overrides: Any) -> EvidenceEntry:
    fields: dict[str, Any] = {
        "entry_id": "e1",
        "concept": CONCEPT,
        "assertion": Assertion.PRESENT_DEFINITE,
        "side": Side.NA,
        "zone": Zone.NA,
        "severity": "n/a",
        "region": REGION,
        "source_node": "assess_a",
        "input": "full",
        "call_id": "c1",
    }
    fields.update(overrides)
    return EvidenceEntry(**fields)


def _state(**overrides: Any) -> State:
    fields: dict[str, Any] = {
        "study_id": "study-hash",
        "split": Split.PILOT,
        "arm": Arm.D,
        "graph_id": "seed-v0-draft",
        "vocabulary_version": "0.1.0-draft",
    }
    fields.update(overrides)
    return State(**fields)


def test_minimal_state_with_one_entry_per_assertion_constructs() -> None:
    entries = [
        _entry(entry_id=f"e{i}", assertion=assertion) for i, assertion in enumerate(Assertion)
    ]
    state = _state(
        regions={REGION: RegionState(status=RegionStatus.ASSESSED)},
        evidence=entries,
    )

    assert [e.assertion for e in state.evidence] == list(Assertion)
    assert state.regions[REGION].status is RegionStatus.ASSESSED


def test_state_defaults_are_empty() -> None:
    state = _state()

    assert state.evidence == []
    assert state.conflicts == []
    assert state.path == []
    assert state.regions == {}
    assert state.report is None


def test_evidence_entry_with_support_constructs() -> None:
    entry = _entry(support=[Support(source=SupportSource.VLM_FULL, agrees=True)])

    assert entry.support[0].agrees is True


def test_arm_run_number_is_separate_from_arm() -> None:
    state = _state(arm=Arm.F, run=2)

    assert state.arm is Arm.F
    assert state.run == 2


def test_split_and_arm_values_match_spec() -> None:
    # the spec's data splits (§8.4, §7.1), plus SMOKE, which labels smoke tests of the models
    # and is not a data split (decision 0016 amendment 2026-11-10)
    data_splits = {s.value for s in Split} - {Split.SMOKE.value}
    assert data_splits == {"PILOT", "TEST", "CONFIRM", "POOL", "DEV", "VAL"}
    assert Split.SMOKE.value == "SMOKE"
    assert {a.value for a in Arm} == {"A", "B", "D", "F"}


@pytest.mark.integrity
def test_r2_other_entry_with_absent_is_rejected() -> None:
    with pytest.raises(ValidationError, match="R2"):
        _entry(concept=OTHER_CONCEPT_ID, other_text="short text", assertion=Assertion.ABSENT)


@pytest.mark.integrity
@pytest.mark.parametrize("assertion", [a for a in Assertion if a is not Assertion.ABSENT])
def test_other_entry_with_non_absent_assertion_constructs(assertion: Assertion) -> None:
    entry = _entry(concept=OTHER_CONCEPT_ID, other_text="short text", assertion=assertion)

    assert entry.assertion is assertion


@pytest.mark.integrity
def test_r2_cannot_be_bypassed_by_assignment() -> None:
    entry = _entry(concept=OTHER_CONCEPT_ID, other_text="short text")

    with pytest.raises(ValidationError):
        entry.assertion = Assertion.ABSENT  # type: ignore[misc]
    assert entry.assertion is Assertion.PRESENT_DEFINITE


@pytest.mark.integrity
def test_other_text_rejected_for_non_other_concept() -> None:
    with pytest.raises(ValidationError):
        _entry(other_text="short text")


@pytest.mark.integrity
def test_other_entry_requires_other_text() -> None:
    with pytest.raises(ValidationError):
        _entry(concept=OTHER_CONCEPT_ID, assertion=Assertion.PRESENT_DEFINITE)


def test_unknown_assertion_value_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _entry(assertion="not_queried")


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        _entry(presence=True)


def test_limitation_sentence_requires_region() -> None:
    """Limitation sentences trace to a not_assessed region (spec §5.5 traceability)."""
    with pytest.raises(ValidationError):
        ReportSentence(text="t", kind=SentenceKind.LIMITATION)

    sentence = ReportSentence(text="t", kind=SentenceKind.LIMITATION, region=REGION)
    assert sentence.region == REGION


@pytest.mark.parametrize("kind", [SentenceKind.FINDING, SentenceKind.NEGATIVE])
def test_region_rejected_for_non_limitation_sentence(kind: SentenceKind) -> None:
    with pytest.raises(ValidationError):
        ReportSentence(text="t", kind=kind, entry_ids=["e1"], region=REGION)

    assert ReportSentence(text="t", kind=kind, entry_ids=["e1"]).region is None


def test_sentence_region_rule_holds_on_assignment() -> None:
    sentence = ReportSentence(text="t", kind=SentenceKind.LIMITATION, region=REGION)

    with pytest.raises(ValidationError):
        sentence.region = None
    assert sentence.region == REGION


def test_report_source_is_the_writer_unless_the_code_template_wrote_it() -> None:
    """CC-1: a report written by the code template is marked, so the final check can
    give it the code checks only."""
    assert Report(text="", version=1).source == "writer"
    assert Report(text="", version=1, source="template").source == "template"
    with pytest.raises(ValidationError):
        Report(text="", version=1, source="model")


def test_failure_record_names_the_refused_targets() -> None:
    """B2.17: a budget_floor names the optional nodes refused at the reserve."""
    plain = FailureRecord(step=1, node_id="n", code=FailureCode.PARSE_FAIL)
    floor = FailureRecord(
        step=3, node_id="decide", code=FailureCode.BUDGET_FLOOR, targets=["zoom_a", "zoom_b"]
    )

    assert plain.targets == []
    assert floor.targets == ["zoom_a", "zoom_b"]


def test_arm_f_requires_run() -> None:
    with pytest.raises(ValidationError):
        _state(arm=Arm.F)


@pytest.mark.parametrize("arm", [a for a in Arm if a is not Arm.F])
def test_run_rejected_for_non_evolved_arm(arm: Arm) -> None:
    with pytest.raises(ValidationError):
        _state(arm=arm, run=1)

    assert _state(arm=arm).run is None


def test_arm_run_rule_holds_on_assignment() -> None:
    state = _state(arm=Arm.D)

    with pytest.raises(ValidationError):
        state.arm = Arm.F
    assert state.arm is Arm.D

    with pytest.raises(ValidationError):
        state.run = 1
    assert state.run is None


@pytest.mark.integrity
def test_r6_merged_entry_traces_to_source_entries() -> None:
    """A bilateral merge has no call of its own; it points at its source entries."""
    merged = _entry(entry_id="m1", side=Side.BILATERAL, call_id=None, derived_from=["e1", "e2"])

    assert merged.call_id is None
    assert merged.derived_from == ["e1", "e2"]


def test_entry_defaults_to_no_derivation() -> None:
    assert _entry().derived_from == []


@pytest.mark.parametrize(
    "provenance",
    [
        {"call_id": None},
        {"call_id": None, "derived_from": []},
        {"call_id": "c1", "derived_from": ["e1"]},
    ],
    ids=["neither", "empty-derived-from", "both"],
)
def test_entry_needs_exactly_one_provenance(provenance: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _entry(**provenance)


def test_replace_returns_changed_copy() -> None:
    entry = _entry()
    changed = entry.replace(assertion=Assertion.INDETERMINATE)

    assert changed.assertion is Assertion.INDETERMINATE
    assert changed.entry_id == entry.entry_id
    assert entry.assertion is Assertion.PRESENT_DEFINITE


@pytest.mark.integrity
def test_r2_replace_rebuilds_through_constructor() -> None:
    entry = _entry(concept=OTHER_CONCEPT_ID, other_text="short text")

    with pytest.raises(ValidationError, match="R2"):
        entry.replace(assertion=Assertion.ABSENT)


def test_replace_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        _entry().replace(presence=True)


def test_support_may_be_neutral() -> None:
    """V7-12: classifier support on an indeterminate entry is recorded but is neither
    agreement nor disagreement (`agrees` None)."""
    support = Support(source=SupportSource.CLASSIFIER, agrees=None, assertion=Assertion.ABSENT)

    assert support.agrees is None
    assert Support.model_validate(support.model_dump()) == support


def test_region_state_has_no_call_count() -> None:
    """V7-16: it was never incremented; per-node calls come from the call log (node_id)."""
    assert "n_calls" not in RegionState.model_fields
    assert "n_calls" not in RegionState(status=RegionStatus.PENDING).model_dump()


@pytest.mark.parametrize("logged", [0, 3])
def test_region_snapshots_logged_with_a_call_count_still_load(logged: int) -> None:
    """Run logs of schemas 1 and 2 hold `n_calls` in every region snapshot; they stay
    readable."""
    region = RegionState.model_validate(
        {"status": "assessed", "n_calls": logged, "queried_concepts": ["ALPHA"]}
    )

    assert (region.status, region.queried_concepts) == (RegionStatus.ASSESSED, ["ALPHA"])
