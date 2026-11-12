"""Process-measure summary from hand-built run logs (spec §10.2; decisions 0005, 0007, 0010,
0011). Every measure is checked against a value worked out by hand below.

Group A (graph `backbone`) has two studies:
- S1: all four regions assessed and every yes/no question answered; one OTHER entry; four
  traced sentences (12 words); two `concept_unmapped`, one `unsupported_negative`; an
  `llm_flag` and a resolved `certainty_mismatch`; study_normal false.
- S2: lung_left not_assessed (with its limitation sentence), heart still pending; two of
  three yes/no questions unanswered; one sentence citing a missing entry (structurally
  traced, not verified) and one citing nothing; a merged entry (not counted for OTHER);
  `parse_fail`, a forced template from the writer (`cause`) and a legacy forced template
  without `cause` at the final-check node; an `unsided_written_separately`, an open
  `certainty_mismatch`, a downgraded `side_conflict`; study_normal undetermined.
Group B (graph `other-graph`) has one study (S3) without a report.
"""

from pathlib import Path
from typing import Any

import pytest

from chestxpg.enums import Assertion, FailureCode, Outcome, RegionStatus, Side, Zone
from chestxpg.state import (
    OTHER_CONCEPT_ID,
    Conflict,
    ConflictStatus,
    EvidenceEntry,
    FailureRecord,
    PathStep,
    RegionState,
    Report,
    ReportSentence,
    SentenceKind,
    State,
    StudyNormal,
)
from chestxpg.tracing import (
    BACKEND_KIND,
    BackendKind,
    JsonlTracer,
    MeasureSummary,
    StudyTotals,
    summarize,
)
from tests.unit.tracing.conftest import (
    VOCAB,
    bare_state,
    call,
    counting_clock,
    decision,
    manifest,
    study,
)


def _summarize(run_dir: Path, **kwargs: Any) -> MeasureSummary:
    return summarize(run_dir, **kwargs)


def _entry(entry_id: str, concept: str, region: str, **overrides: Any) -> EvidenceEntry:
    fields: dict[str, Any] = {
        "entry_id": entry_id,
        "concept": concept,
        "assertion": Assertion.ABSENT,
        "side": Side.NA,
        "zone": Zone.NA,
        "severity": "n/a",
        "region": region,
        "source_node": f"assess_{region}",
        "input": "full_image",
        "call_id": f"c-{entry_id}",
    }
    fields.update(overrides)
    return EvidenceEntry(**fields)


def _assessed(region: str) -> RegionState:
    return RegionState(
        status=RegionStatus.ASSESSED,
        queried_concepts=VOCAB.question_set(region).finding_concepts,
    )


def _report(*sentences: ReportSentence) -> Report:
    return Report(text=" ".join(s.text for s in sentences), version=2, sentences=list(sentences))


def _s1() -> State:
    state = bare_state("S1")
    state.regions = {r: _assessed(r) for r in VOCAB.region_ids()}
    state.evidence = [
        _entry("e1", "AIR_LEAK", "lung_right"),
        _entry("e2", "AIR_LEAK", "lung_left"),
        _entry("e3", "AIR_LEAK", "pleura"),
        _entry("e4", "PLEURAL_FLUID", "pleura"),
        _entry("e5", "BIG_HEART", "heart"),
        _entry(
            "e6",
            OTHER_CONCEPT_ID,
            "lung_right",
            assertion=Assertion.PRESENT_PROBABLE,
            other_text="small",
        ),
    ]
    final = _report(
        ReportSentence(
            text="No air leak.", entry_ids=["e1", "e2", "e3"], kind=SentenceKind.NEGATIVE
        ),
        ReportSentence(text="There is small.", entry_ids=["e6"], kind=SentenceKind.FINDING),
        ReportSentence(text="No pleural fluid.", entry_ids=["e4"], kind=SentenceKind.NEGATIVE),
        ReportSentence(text="No big heart.", entry_ids=["e5"], kind=SentenceKind.NEGATIVE),
    )
    state.report = final
    state.report_versions = [Report(text="draft", version=1), final]
    state.conflicts = [
        Conflict(entry_ids=["e1"], type="llm_flag", status=ConflictStatus.OPEN),
        Conflict(entry_ids=["e2", "e3"], type="certainty_mismatch", status=ConflictStatus.RESOLVED),
    ]
    state.failures = [
        FailureRecord(step=2, node_id="assess_lung_right", code=FailureCode.CONCEPT_UNMAPPED),
        FailureRecord(step=2, node_id="assess_lung_right", code=FailureCode.CONCEPT_UNMAPPED),
        FailureRecord(step=20, node_id="final", code=FailureCode.UNSUPPORTED_NEGATIVE),
    ]
    state.derived.study_normal = StudyNormal.FALSE
    return state


def _s2() -> State:
    state = bare_state("S2")
    state.regions = {
        "lung_right": _assessed("lung_right"),
        "lung_left": RegionState(
            status=RegionStatus.NOT_ASSESSED,
            not_assessed_concepts=VOCAB.question_set("lung_left").finding_concepts,
        ),
        "pleura": _assessed("pleura"),
        "heart": RegionState(status=RegionStatus.PENDING),
    }
    state.evidence = [
        _entry("e1", "LUNG_SPOT", "lung_right", assertion=Assertion.PRESENT_DEFINITE),
        _entry("e2", "AIR_LEAK", "pleura"),
        _entry(
            "m1",
            "LUNG_SPOT",
            "lung_right",
            assertion=Assertion.PRESENT_DEFINITE,
            side=Side.BILATERAL,
            call_id=None,
            derived_from=["e1", "e1b"],
        ),
    ]
    state.report = _report(
        ReportSentence(
            text="There is right lung spot.", entry_ids=["e1"], kind=SentenceKind.FINDING
        ),
        ReportSentence(
            text="The left lung is not adequately assessed.",
            kind=SentenceKind.LIMITATION,
            region="lung_left",
        ),
        ReportSentence(
            text="There is pleural thing.", entry_ids=["gone"], kind=SentenceKind.FINDING
        ),
        ReportSentence(text="Something.", kind=SentenceKind.FINDING),
    )
    state.report_versions = [state.report]
    state.conflicts = [
        Conflict(entry_ids=["e1"], type="unsided_written_separately", status=ConflictStatus.OPEN),
        Conflict(entry_ids=["e1"], type="certainty_mismatch", status=ConflictStatus.OPEN),
        Conflict(entry_ids=["e1"], type="side_conflict", status=ConflictStatus.DOWNGRADED),
    ]
    state.failures = [
        FailureRecord(step=4, node_id="assess_lung_left", code=FailureCode.PARSE_FAIL),
        FailureRecord(
            step=18, node_id="generate", code=FailureCode.FORCED_TEMPLATE, cause="budget"
        ),
        # written before FailureRecord.cause existed: no cause
        FailureRecord(step=20, node_id="final", code=FailureCode.FORCED_TEMPLATE),
    ]
    state.derived.study_normal = StudyNormal.UNDETERMINED
    return state


def _s3() -> State:
    state = bare_state("S3", graph_id="other-graph")
    state.regions = {r: _assessed(r) for r in VOCAB.region_ids()}
    state.derived.study_normal = StudyNormal.TRUE
    return state


def _totals(calls: int, tokens_in: int, tokens_out: int, latency: float) -> StudyTotals:
    return StudyTotals(
        calls=calls, tokens_in=tokens_in, tokens_out=tokens_out, latency_s=latency, gpu_seconds=None
    )


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    path = tmp_path / "run"
    with JsonlTracer(path, manifest=manifest(), clock=counting_clock()) as tracer:
        tracer.log_call(call("S1"))
        tracer.log_call(call("S1"))
        tracer.log_call(call("S2", tokens_in=20, tokens_out=10, latency_s=2.0))
        tracer.log_call(call("S2", node_id="verify"))
        tracer.log_call(call("S3", graph_id="other-graph"))
        tracer.log_decision(decision("S1"))  # adherence True
        tracer.log_decision(  # advice generated but discarded, no suggestion
            decision("S1", suggested_action=None, adherence=None, discarded=True)
        )
        tracer.log_decision(  # only `proceed`: no advice
            decision(
                "S1",
                admissible=["proceed"],
                guidance_input_hash=None,
                advice_text="",
                suggested_action=None,
                chosen_action="proceed",
                adherence=None,
            )
        )
        tracer.log_decision(decision("S2", chosen_action="proceed", adherence=False))
        tracer.log_study(study(_s1(), totals=_totals(2, 20, 10, 2.0)))
        tracer.log_study(study(_s2(), totals=_totals(2, 30, 15, 3.0)))
        tracer.log_study(study(_s3(), totals=_totals(1, 10, 5, 1.0)))
    return path


def _group(summary: Any, graph_id: str) -> Any:
    (group,) = [g for g in summary.groups if g.key.graph_id == graph_id]
    return group


def _rate(rate: Any) -> tuple[int, int]:
    return (rate.numerator, rate.denominator)


# ---------------------------------------------------------------------------
# grouping
# ---------------------------------------------------------------------------


def test_groups_by_run_arm_and_graph(run_dir: Path) -> None:
    summary = _summarize(run_dir)

    keys = [(g.key.run_id, g.key.arm.value, g.key.graph_id) for g in summary.groups]
    assert keys == [("run-1", "D", "backbone"), ("run-1", "D", "other-graph")]
    assert [g.n_studies for g in summary.groups] == [2, 1]


# ---------------------------------------------------------------------------
# coverage, limitation, traceability
# ---------------------------------------------------------------------------


def test_region_coverage_and_not_assessed_rate(run_dir: Path) -> None:
    a = _group(_summarize(run_dir), "backbone")

    assert _rate(a.region_coverage) == (7, 8)  # S2's heart is still pending
    assert a.region_coverage.value == pytest.approx(0.875)
    assert {r: _rate(v) for r, v in a.not_assessed_by_region.items()} == {
        "heart": (0, 2),
        "lung_left": (1, 2),
        "lung_right": (0, 2),
        "pleura": (0, 2),
    }


def test_limitation_sentences(run_dir: Path) -> None:
    a = _group(_summarize(run_dir), "backbone")

    assert _rate(a.limitation_sentence_rate) == (1, 1)
    assert a.limitation_sentences_per_study.mean == pytest.approx(0.5)


def test_traceability_structural_and_verified(run_dir: Path) -> None:
    """S2 cites an entry that does not exist: structurally traced, not verified."""
    a = _group(_summarize(run_dir), "backbone")

    assert _rate(a.traceability_structural) == (7, 8)
    assert _rate(a.traceability_verified) == (6, 8)


# ---------------------------------------------------------------------------
# vocabulary-related rates
# ---------------------------------------------------------------------------


def test_other_rate_excludes_merged_entries(run_dir: Path) -> None:
    a = _group(_summarize(run_dir), "backbone")

    assert _rate(a.other_rate) == (1, 8)
    assert _rate(a.studies_with_other) == (1, 2)


def test_unanswered_pertinent_negatives_need_the_vocabulary(run_dir: Path) -> None:
    without = _group(_summarize(run_dir), "backbone")
    assert without.unanswered_pertinent_negatives is None
    assert without.studies_with_unanswered is None

    a = _group(_summarize(run_dir, vocabulary=VOCAB), "backbone")
    # S1: 5 yes/no questions, all answered; S2: 3 asked (lung_right, pleura), 2 unanswered
    assert _rate(a.unanswered_pertinent_negatives) == (2, 8)
    assert _rate(a.studies_with_unanswered) == (1, 2)


def test_vocabulary_must_match_the_manifest_hash(run_dir: Path) -> None:
    import yaml

    from chestxpg.tracing import TracingError
    from chestxpg.vocab import Vocabulary
    from tests.conftest import FIXTURES_DIR

    other = Vocabulary(
        yaml.safe_load((FIXTURES_DIR / "vocab" / "valid_minimal.yaml").read_text(encoding="utf-8")),
        source_bytes=b"different bytes",
    )
    with pytest.raises(TracingError) as exc:
        _summarize(run_dir, vocabulary=other)
    assert exc.value.code == "vocabulary_mismatch"


# ---------------------------------------------------------------------------
# failures, forced template, conflicts
# ---------------------------------------------------------------------------


def test_failure_counts_by_code(run_dir: Path) -> None:
    a = _group(_summarize(run_dir), "backbone")
    counts = {code: (c.total, _rate(c.studies)) for code, c in a.failures_by_code.items()}

    assert set(counts) == {c.value for c in FailureCode}  # every code, zeros included
    assert counts["concept_unmapped"] == (2, (1, 2))
    assert counts["unsupported_negative"] == (1, (1, 2))
    assert counts["parse_fail"] == (1, (1, 2))
    assert counts["forced_template"] == (2, (1, 2))
    assert counts["budget_floor"] == (0, (0, 2))
    assert a.failures_by_code["concept_unmapped"].per_study == pytest.approx(1.0)


def test_forced_template_by_cause(run_dir: Path) -> None:
    """S2: one budget exhaustion; one record written before the cause existed. Budget
    exhaustion is the only cause left (spec v0.7.3 §2.6)."""
    a = _group(_summarize(run_dir), "backbone")
    causes = {cause: c.total for cause, c in a.forced_template_by_cause.items()}

    assert causes == {"budget": 1, "unknown": 1}


def test_causes_retired_by_spec_v0_7_3_count_as_unknown(tmp_path: Path) -> None:
    """Older logs: the writer's and the final check's forced templates (§2.6 removes
    both) and records without a cause."""
    state = bare_state("S1")
    state.failures = [
        FailureRecord(step=1, node_id="generate", code=FailureCode.FORCED_TEMPLATE, cause=c)
        for c in ("writer", "final_check", None)
    ]
    path = tmp_path / "run"
    with JsonlTracer(path, manifest=manifest(), clock=counting_clock()) as tracer:
        tracer.log_study(study(state))
    a = _group(_summarize(path), "backbone")

    causes = {cause: c.total for cause, c in a.forced_template_by_cause.items()}
    assert causes == {"budget": 0, "unknown": 3}


def test_advisory_conflicts_are_reported_apart_from_handled_ones(run_dir: Path) -> None:
    a = _group(_summarize(run_dir), "backbone")

    advisory = {t: (c.total, c.by_status) for t, c in a.conflicts_advisory.items()}
    handled = {t: (c.total, c.by_status) for t, c in a.conflicts_handled.items()}
    assert advisory == {
        "llm_flag": (1, {"open": 1}),
        "unsided_written_separately": (1, {"open": 1}),
    }
    assert handled == {
        "certainty_mismatch": (2, {"open": 1, "resolved": 1}),
        "side_conflict": (1, {"downgraded": 1}),
    }


def test_certainty_mismatch_rate(run_dir: Path) -> None:
    a = _group(_summarize(run_dir), "backbone")

    assert a.certainty_mismatch.total == 2
    assert _rate(a.certainty_mismatch.studies) == (2, 2)


# ---------------------------------------------------------------------------
# advice, cost, report, study_normal
# ---------------------------------------------------------------------------


def test_advice_adherence_and_discarded_advice(run_dir: Path) -> None:
    a = _group(_summarize(run_dir), "backbone")

    assert _rate(a.advice_adherence) == (1, 2)  # decisions with a suggested action
    assert _rate(a.discarded_advice) == (1, 3)  # decisions where advice was generated


def test_cost_per_study_and_per_node(run_dir: Path) -> None:
    a = _group(_summarize(run_dir), "backbone")

    assert (a.calls_per_study.mean, a.calls_per_study.max) == (2.0, 2.0)
    assert a.tokens_in_per_study.mean == pytest.approx(25.0)
    assert a.tokens_out_per_study.total == pytest.approx(25.0)
    assert a.latency_s_per_study.median == pytest.approx(2.5)
    assert a.gpu_seconds_per_study.n == 0  # no GPU time logged
    heart, verify = a.per_node["assess_heart"], a.per_node["verify"]
    assert (heart.calls, heart.tokens_in, heart.tokens_out) == (3, 40, 20)
    assert heart.latency_s == pytest.approx(4.0)
    assert heart.calls_per_study == pytest.approx(1.5)
    assert (verify.calls, verify.calls_per_study) == (1, pytest.approx(0.5))


def test_wall_clock_per_study_over_studies_that_logged_it(tmp_path: Path) -> None:
    """§6 step 7 (B2.15). Studies logged before the field existed have none."""
    path = tmp_path / "run"
    with JsonlTracer(path, manifest=manifest(), clock=counting_clock()) as tracer:
        for state, wall in ((_s1(), 4.0), (_s2(), 6.0), (_s3(), None)):
            totals = {"wall_clock_s": wall} if wall is not None else {}
            tracer.log_study(
                study(
                    state,
                    totals=StudyTotals(
                        calls=1,
                        tokens_in=1,
                        tokens_out=1,
                        latency_s=0.5,
                        gpu_seconds=None,
                        **totals,
                    ),
                )
            )
    summary = _summarize(path)
    a = _group(summary, "backbone")

    assert (a.wall_clock_s_per_study.n, a.wall_clock_s_per_study.mean) == (2, 5.0)
    assert _group(summary, "other-graph").wall_clock_s_per_study.n == 0
    assert "| wall-clock (s) per study | 5.00 | median 5.00, max 6, n=2 |" in (
        path / "summary.md"
    ).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# guidance calls, failures per node and decision node (B2.17)
# ---------------------------------------------------------------------------


def test_guidance_call_rate_and_guidance_calls_per_study(run_dir: Path) -> None:
    """§10.2, §9.3: decisions with a guidance call / decisions (DECIDE visits); guidance
    calls per study, reported apart from all calls."""
    a = _group(_summarize(run_dir), "backbone")

    assert _rate(a.guidance_call_rate) == (3, 4)  # S1: 2 of 3 (one only `proceed`); S2: 1
    calls = a.guidance_calls_per_study
    assert (calls.n, calls.total, calls.max) == (2, 3.0, 2.0)
    assert _group(_summarize(run_dir), "other-graph").guidance_call_rate.denominator == 0


def test_failures_by_node(run_dir: Path) -> None:
    a = _group(_summarize(run_dir), "backbone")
    by_node = {
        node: {code: (c.total, _rate(c.studies)) for code, c in codes.items()}
        for node, codes in a.failures_by_node.items()
    }

    assert by_node == {
        "assess_lung_left": {"parse_fail": (1, (1, 2))},
        "assess_lung_right": {"concept_unmapped": (2, (1, 2))},
        "final": {"forced_template": (1, (1, 2)), "unsupported_negative": (1, (1, 2))},
        "generate": {"forced_template": (1, (1, 2))},
    }


def _floor(
    step: int, node_id: str | None, code: FailureCode = FailureCode.BUDGET_FLOOR, detail: str = ""
) -> FailureRecord:
    return FailureRecord(step=step, node_id=node_id, code=code, detail=detail)


def test_budget_floor_by_decision_node_and_study_level_failures(tmp_path: Path) -> None:
    s1, s2 = bare_state("S1"), bare_state("S2")
    s1.failures = [_floor(3, "decide_pleura"), _floor(1, "assess_pleura")]  # DECIDE; trigger
    s2.failures = [_floor(0, None, FailureCode.SYSTEM_FAIL)]
    path = tmp_path / "run"
    with JsonlTracer(path, manifest=manifest(), clock=counting_clock()) as tracer:
        for name in ("S1", "S2"):
            tracer.log_decision(decision(name, decision_node="decide_pleura"))
        tracer.log_decision(decision("S2", decision_node="decide_heart"))
        tracer.log_study(study(s1))
        tracer.log_study(study(s2))
    a = _group(_summarize(path), "backbone")

    floors = {n: (c.total, _rate(c.studies)) for n, c in a.budget_floor_by_decision_node.items()}
    assert floors == {"decide_heart": (0, (0, 2)), "decide_pleura": (1, (1, 2))}
    assert set(a.failures_by_node) == {"assess_pleura", "decide_pleura", "(study level)"}
    assert a.failures_by_node["(study level)"]["system_fail"].total == 1


def _path(*nodes: str) -> list[PathStep]:
    return [PathStep(step=i, node_id=n, outcome=Outcome.OK) for i, n in enumerate(nodes)]


def _refused(step: int, node_id: str, *targets: str) -> FailureRecord:
    return FailureRecord(
        step=step, node_id=node_id, code=FailureCode.BUDGET_FLOOR, targets=list(targets)
    )


def test_budget_floor_per_trigger_edge_and_decide_visits(tmp_path: Path) -> None:
    """Per TRIGGERS edge (triggering node -> refused target), per decision node, and the
    DECIDE visits of the final attempts, so per-visit rates can be computed."""
    s1, s2 = bare_state("S1"), bare_state("S2")
    s1.path = _path("start", "assess_pleura", "decide_pleura", "decide_heart", "decide_pleura")
    s1.failures = [
        _refused(1, "assess_pleura", "zoom_left"),
        _refused(1, "assess_pleura", "zoom_right"),
        _refused(2, "decide_pleura", "probe_pleura", "zoom_pleura"),  # one visit, two options
    ]
    s2.path = _path("start", "assess_pleura", "decide_pleura")
    s2.failures = [_refused(1, "assess_pleura", "zoom_left")]
    path = tmp_path / "run"
    with JsonlTracer(path, manifest=manifest(), clock=counting_clock()) as tracer:
        for name, node in (
            ("S1", "decide_pleura"),
            ("S1", "decide_heart"),
            ("S2", "decide_pleura"),
        ):
            tracer.log_decision(decision(name, decision_node=node))
        tracer.log_study(study(s1))
        tracer.log_study(study(s2))
    a = _group(_summarize(path), "backbone")

    triggers = {e: (c.total, _rate(c.studies)) for e, c in a.budget_floor_by_trigger.items()}
    assert triggers == {
        "assess_pleura -> zoom_left": (2, (2, 2)),
        "assess_pleura -> zoom_right": (1, (1, 2)),
    }
    assert a.decide_visits == {"decide_heart": 1, "decide_pleura": 3}
    assert a.budget_floor_by_decision_node["decide_pleura"].total == 1  # refused visits
    markdown = (path / "summary.md").read_text(encoding="utf-8")
    assert "| budget_floor at assess_pleura -> zoom_left | 2 | studies 2/2 |" in markdown
    assert "| DECIDE visits: decide_pleura | 3 | |" in markdown


# ---------------------------------------------------------------------------
# cross-region side inconsistency; template checks (B2.25)
# ---------------------------------------------------------------------------

P = Assertion.PRESENT_DEFINITE


def _sided(entry_id: str, concept: str, region: str, side: Side, **fields: Any) -> EvidenceEntry:
    return _entry(entry_id, concept, region, **{"assertion": P, "side": side, **fields})


def _b2_25_run(tmp_path: Path) -> Path:
    inconsistent = bare_state("A")  # right from the right lung, bilateral from the pleura
    inconsistent.evidence = [
        _sided("r", "AIR_LEAK", "lung_right", Side.RIGHT),
        _sided("b", "AIR_LEAK", "pleura", Side.BILATERAL, assertion=Assertion.INDETERMINATE),
        _sided("o1", OTHER_CONCEPT_ID, "lung_right", Side.RIGHT, other_text="rib notch"),
        _sided("o2", OTHER_CONCEPT_ID, "pleura", Side.BILATERAL, other_text="rib notch"),
    ]
    inconsistent.failures = [
        _floor(18, "final", FailureCode.FINAL_CHECK_FAILED, "contradiction"),
    ]
    inconsistent.report = _report(ReportSentence(text="A.", kind=SentenceKind.FINDING))
    consistent = bare_state("B")
    consistent.evidence = [
        # a bilateral merge of the two lungs: its sources are not written, so no conflict
        _sided("r", "LUNG_SPOT", "lung_right", Side.RIGHT),
        _sided("l", "LUNG_SPOT", "lung_left", Side.LEFT),
        _sided(
            "m", "LUNG_SPOT", "lung_right", Side.BILATERAL, call_id=None, derived_from=["r", "l"]
        ),
        # different OTHER texts are different findings
        _sided("o1", OTHER_CONCEPT_ID, "lung_right", Side.RIGHT, other_text="rib notch"),
        _sided("o2", OTHER_CONCEPT_ID, "pleura", Side.BILATERAL, other_text="skin fold"),
        # one region holding both sides is not cross-region; absent entries never count
        _sided("p1", "AIR_LEAK", "pleura", Side.BILATERAL),
        _sided("p2", "AIR_LEAK", "pleura", Side.RIGHT),
        _entry("a", "AIR_LEAK", "lung_left", side=Side.LEFT),
    ]
    consistent.failures = [
        _floor(18, "final", FailureCode.FINAL_CHECK_FAILED, "coverage, contradiction"),
    ]
    consistent.report = _report(ReportSentence(text="B.", kind=SentenceKind.FINDING))
    untouched = bare_state("C")  # the budget's forced template, passing its checks
    untouched.failures = [_floor(17, "generate", FailureCode.FORCED_TEMPLATE)]
    untouched.report = _report(ReportSentence(text="C.", kind=SentenceKind.FINDING))
    path = tmp_path / "run"
    with JsonlTracer(path, manifest=manifest(), clock=counting_clock()) as tracer:
        for state in (inconsistent, consistent, untouched, bare_state("D")):
            tracer.log_study(study(state))
    return path


def test_cross_region_side_inconsistency_per_study_and_per_concept(tmp_path: Path) -> None:
    """v0.7.1 §10.2 (CC-3): a (concept, OTHER text) whose present_*/indeterminate entries
    include `bilateral` from one region and a one-sided entry from another."""
    a = _group(_summarize(_b2_25_run(tmp_path)), "backbone")

    assert _rate(a.side_inconsistency) == (1, 4)
    assert {k: _rate(r) for k, r in a.side_inconsistency_by_concept.items()} == {
        "AIR_LEAK": (1, 4),
        "OTHER": (1, 4),
    }


def test_final_check_failed_rate_and_counts_by_check(tmp_path: Path) -> None:
    """Spec v0.7.3 §2.6 (`template_check_failed` renamed): studies with a failing code
    check / studies with a report, which every report gets now; counts per check name,
    zeros included. D has no report."""
    a = _group(_summarize(_b2_25_run(tmp_path)), "backbone")

    assert _rate(a.final_check_failed) == (2, 3)
    assert a.final_check_failed_by_check == {
        "coverage": 1,
        "traceability": 0,
        "contradiction": 2,
        "laterality": 0,
        "negative_provenance": 0,
    }


def test_new_measures_are_in_the_markdown_summary(tmp_path: Path) -> None:
    path = _b2_25_run(tmp_path)
    _summarize(path)
    markdown = (path / "summary.md").read_text(encoding="utf-8")

    assert "| guidance-call rate | n/a | 0/0 |" in markdown
    assert "| cross-region side inconsistency | 0.250 | 1/4 |" in markdown
    assert "| side inconsistency: AIR_LEAK | 0.250 | 1/4 |" in markdown
    assert "| final_check_failed (studies with a report) | 0.667 | 2/3 |" in markdown
    assert "| final_check_failed: contradiction | 2 | |" in markdown
    assert "| failures at final: final_check_failed | 2 | studies 2/4 |" in markdown
    assert "template_check_failed" not in markdown


# ---------------------------------------------------------------------------
# OTHER naming an active concept (spec v0.7 §10.2, §4.5; V7-9, B2.8)
# ---------------------------------------------------------------------------


def _b2_8_run(tmp_path: Path) -> Path:
    misplaced = bare_state("A")
    misplaced.evidence = [
        _sided("o1", OTHER_CONCEPT_ID, "pleura", Side.RIGHT, other_text="lung spot"),  # display
        _sided("o2", OTHER_CONCEPT_ID, "heart", Side.NA, other_text="small free air bubble"),
        _sided("o3", OTHER_CONCEPT_ID, "pleura", Side.LEFT, other_text="skin fold"),
    ]
    named_elsewhere = bare_state("B")  # the concept itself is no OTHER text
    named_elsewhere.evidence = [
        _sided("s", "LUNG_SPOT", "lung_right", Side.RIGHT),
        _sided("o4", OTHER_CONCEPT_ID, "heart", Side.NA, other_text="calcified granuloma"),
    ]
    path = tmp_path / "run"
    with JsonlTracer(path, manifest=manifest(), clock=counting_clock()) as tracer:
        for state in (misplaced, named_elsewhere, bare_state("C")):
            tracer.log_study(study(state))
    return path


def test_other_naming_an_active_concept_per_entry_study_and_region(tmp_path: Path) -> None:
    """An active concept's display name or synonym ("lung spot", "free air") in OTHER text:
    entries over OTHER entries, studies over studies, and per region (every region)."""
    a = _group(_summarize(_b2_8_run(tmp_path), vocabulary=VOCAB), "backbone")

    assert _rate(a.other_naming_active) == (2, 4)
    assert _rate(a.studies_with_other_naming_active) == (1, 3)
    by_region = {r: (c.total, _rate(c.studies)) for r, c in a.other_naming_active_by_region.items()}
    assert by_region == {
        "lung_right": (0, (0, 3)),
        "lung_left": (0, (0, 3)),
        "pleura": (1, (1, 3)),
        "heart": (1, (1, 3)),
    }


def test_other_naming_an_active_concept_needs_the_vocabulary(tmp_path: Path) -> None:
    a = _group(_summarize(_b2_8_run(tmp_path)), "backbone")

    assert a.other_naming_active is None
    assert a.studies_with_other_naming_active is None
    assert a.other_naming_active_by_region == {}


def test_other_naming_an_active_concept_is_in_the_markdown_summary(tmp_path: Path) -> None:
    path = _b2_8_run(tmp_path)
    _summarize(path, vocabulary=VOCAB)
    markdown = (path / "summary.md").read_text(encoding="utf-8")

    assert "| OTHER naming an active concept | 0.500 | 2/4 |" in markdown
    assert "| studies with OTHER naming an active concept | 0.333 | 1/3 |" in markdown
    assert "| OTHER naming an active concept: pleura | 1 | studies 1/3 |" in markdown


def test_report_length_and_study_normal(run_dir: Path) -> None:
    summary = _summarize(run_dir)
    a, b = _group(summary, "backbone"), _group(summary, "other-graph")

    assert (a.report_words.mean, a.report_words.max) == (pytest.approx(14.5), 17.0)
    assert a.report_sentences.mean == pytest.approx(4.0)
    assert b.report_words.n == 0  # S3 has no report
    assert a.study_normal == {"false": 1, "true": 0, "undetermined": 1, "missing": 0}
    assert b.study_normal == {"false": 0, "true": 1, "undetermined": 0, "missing": 0}


# ---------------------------------------------------------------------------
# outputs
# ---------------------------------------------------------------------------


def test_summary_json_and_markdown_are_written(run_dir: Path) -> None:
    summary = _summarize(run_dir)

    saved = (run_dir / "summary.json").read_text(encoding="utf-8")
    assert type(summary).model_validate_json(saved) == summary
    markdown = (run_dir / "summary.md").read_text(encoding="utf-8")
    assert "run-1 / D / backbone" in markdown
    assert "| region coverage | 0.875 | 7/8 |" in markdown
    assert "| traceability (verified) | 0.750 | 6/8 |" in markdown


SIMULATED = "**SIMULATED (scripted backends)**"


def test_scripted_backends_are_flagged_in_the_summary(tmp_path: Path) -> None:
    """A run on scripted backends can never be read as real results (decision 0011
    amendment): the manifest config records it, summary.json carries it, summary.md says
    SIMULATED in its header."""
    config = {BACKEND_KIND: BackendKind.SCRIPTED.value}
    with JsonlTracer(tmp_path / "run", manifest=manifest(config=config), clock=counting_clock()):
        pass

    summary = _summarize(tmp_path / "run")
    markdown = (tmp_path / "run" / "summary.md").read_text(encoding="utf-8")

    assert summary.backend_kind is BackendKind.SCRIPTED
    assert markdown.splitlines()[2].startswith(SIMULATED), markdown  # right under the title
    assert "Backends: scripted" in markdown


def test_model_backends_are_named_without_the_simulated_line(tmp_path: Path) -> None:
    config = {BACKEND_KIND: BackendKind.MODEL.value}
    with JsonlTracer(tmp_path / "run", manifest=manifest(config=config), clock=counting_clock()):
        pass

    summary = _summarize(tmp_path / "run")
    markdown = (tmp_path / "run" / "summary.md").read_text(encoding="utf-8")

    assert summary.backend_kind is BackendKind.MODEL
    assert "Backends: model" in markdown and "SIMULATED" not in markdown


def test_unrecorded_backend_kind_is_stated(run_dir: Path) -> None:
    summary = _summarize(run_dir)
    markdown = (run_dir / "summary.md").read_text(encoding="utf-8")

    assert summary.backend_kind is None
    assert "Backends: not recorded" in markdown and "SIMULATED" not in markdown


def test_unknown_backend_kind_is_a_log_problem(tmp_path: Path) -> None:
    config = {BACKEND_KIND: "simulated-ish"}
    with JsonlTracer(tmp_path / "run", manifest=manifest(config=config), clock=counting_clock()):
        pass

    summary = _summarize(tmp_path / "run")

    assert summary.backend_kind is None
    assert any("backend_kind" in p.message for p in summary.problems)


def test_empty_run_gives_empty_groups(tmp_path: Path) -> None:
    with JsonlTracer(tmp_path / "run", manifest=manifest(), clock=counting_clock()):
        pass

    assert _summarize(tmp_path / "run").groups == []
