"""FINAL_CHECK runner, the single variant F1 (spec v0.7 §5.5; v0.7.3 W-1 §2.2; R3; decision
0010). One pass: code repairs, the code checks and one advisory LLM review. Nothing
regenerates and nothing replaces the report: a failing code check keeps it and is logged
`final_check_failed`; an LLM flag is logged `contradiction_unresolved`."""

import pytest

from chestxpg.backends.scripted import ScriptedTextLLM
from chestxpg.backends.types import TextLLMRole
from chestxpg.enums import Assertion, RegionStatus, Side
from chestxpg.executor.runners import plan_report, standard_runners
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import FinalCheckNode, Graph, NodeType
from chestxpg.state import (
    EvidenceEntry,
    FinalCheckResult,
    Report,
    ReportSentence,
    ReportSource,
    SentenceKind,
    State,
)
from chestxpg.vocab import Vocabulary
from tests.unit.executor.runners.conftest import Ran, entry, run_node, state_with
from tests.unit.executor.runners.test_writer import _normal

A = Assertion
F = SentenceKind.FINDING
ALL_ASSESSED = {r: RegionStatus.ASSESSED for r in ["lung_right", "lung_left", "pleura", "heart"]}


def _report(*sentences: ReportSentence, version: int = 1) -> Report:
    return Report(
        text=" ".join(s.text for s in sentences), version=version, sentences=list(sentences)
    )


def _with_report(state: State, *sentences: ReportSentence) -> State:
    state.report = _report(*sentences)
    state.report_versions = [state.report]
    return state


def review(flagged: bool, indices: list[int] | None = None) -> dict:
    """An LLM contradiction review (decision 0017, item 4)."""
    found = indices if indices is not None else ([1] if flagged else [])
    return {"contradiction": flagged, "sentence_indices": found, "reason": "x" if flagged else ""}


def _check(
    vocab: Vocabulary,
    graph: Graph,
    state: State,
    variant: str = "F1_full",
    *,
    flagged: bool = False,
) -> tuple[Ran, ScriptedTextLLM]:
    """One FINAL_CHECK visit. Every visit makes exactly one call, the LLM review, and keeps
    the report's version (spec v0.7.3 C.6 statement 2)."""
    llm = ScriptedTextLLM({TextLLMRole.FINAL_CHECK: [review(flagged)]})
    node = FinalCheckNode(id="final", type=NodeType.FINAL_CHECK, variant=variant)
    ran = run_node(vocab, graph, node, state, make_backends(text_llm=llm))
    assert [c.template_id for c in ran.ctx.calls] == ["final_check:F1"]
    assert [r.role for r in llm.requests] == [TextLLMRole.FINAL_CHECK]
    assert ran.state.report is not None and state.report is not None
    assert ran.state.report.version == state.report.version
    assert len(ran.state.report_versions) == len(state.report_versions)
    return ran, llm


def _texts(ran: Ran) -> list[str]:
    assert ran.state.report is not None
    return [s.text for s in ran.state.report.sentences]


def _fields(result: FinalCheckResult | None) -> tuple[bool | None, ...]:
    assert result is not None
    return (
        result.coverage,
        result.traceability,
        result.contradiction,
        result.laterality,
        result.negative_provenance,
    )


def test_clean_report_passes_every_check(vocab: Vocabulary, graph: Graph) -> None:
    state = _normal()
    state = _with_report(state, *plan_report(state, vocab))
    ran, _ = _check(vocab, graph, state)

    assert ran.failures == []
    assert ran.state.report.sentences == state.report.sentences  # type: ignore[union-attr]
    assert _fields(ran.state.report.final_check) == (True, True, True, True, True)  # type: ignore[union-attr]
    assert ran.state.report.source is ReportSource.WRITER  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# code repairs
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_unsupported_negative_is_removed_and_logged(vocab: Vocabulary, graph: Graph) -> None:
    """R3: a negative must trace to the absent entries of every asker. The repaired report
    passes; the removal is logged and recorded, not a `final_check_failed`."""
    state = _normal()
    planned = plan_report(state, vocab)
    bogus = ReportSentence(text="No lung spot.", entry_ids=["n1"], kind=SentenceKind.NEGATIVE)
    ran, _ = _check(vocab, graph, _with_report(state, *planned, bogus))

    assert "No lung spot." not in _texts(ran)
    assert ran.codes == ["unsupported_negative"]
    assert ran.state.report.final_check.negative_provenance is False  # type: ignore[union-attr]


def test_missing_limitation_sentence_is_added(vocab: Vocabulary, graph: Graph) -> None:
    state = _normal()
    state.regions = {
        **state.regions,
        "heart": state.regions["heart"].model_copy(update={"status": RegionStatus.NOT_ASSESSED}),
    }
    findings_only = [s for s in plan_report(state, vocab) if s.kind is not SentenceKind.LIMITATION]
    ran, _ = _check(vocab, graph, _with_report(state, *findings_only))

    limitation = ran.state.report.sentences[-1]  # type: ignore[union-attr]
    assert (limitation.kind, limitation.region, limitation.text) == (
        SentenceKind.LIMITATION,
        "heart",
        "The heart is not adequately assessed.",
    )
    assert ran.failures == []


# ---------------------------------------------------------------------------
# a failing code check keeps the report and is logged (spec v0.7.3 §2.2)
# ---------------------------------------------------------------------------


def test_an_untraced_sentence_is_kept_and_logged(vocab: Vocabulary, graph: Graph) -> None:
    state = state_with(
        ALL_ASSESSED, [entry("s", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)]
    )
    bad = ReportSentence(text="There is a large right lung spot.", entry_ids=["s"], kind=F)
    ran, _ = _check(vocab, graph, _with_report(state, bad))

    assert _texts(ran) == ["There is a large right lung spot."]  # kept, never regenerated
    assert ran.failures == [("final_check_failed", "traceability")]
    assert _fields(ran.state.report.final_check) == (True, False, True, True, True)  # type: ignore[union-attr]


def test_a_contradiction_rule_failure_is_kept_and_logged(vocab: Vocabulary, graph: Graph) -> None:
    """Rule (b): the same concept written right and bilateral."""
    right = entry("r", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    left = entry("l", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_left", Side.LEFT)
    merged = entry(
        "m",
        "LUNG_SPOT",
        A.PRESENT_DEFINITE,
        "lung_right",
        Side.BILATERAL,
        call_id=None,
        derived_from=["r", "l"],
    )
    sentences = [
        ReportSentence(text="There is right lung spot.", entry_ids=["r"], kind=F),
        ReportSentence(text="There is bilateral lung spot.", entry_ids=["m"], kind=F),
    ]
    state = state_with(ALL_ASSESSED, [right, left, merged])
    ran, _ = _check(vocab, graph, _with_report(state, *sentences))

    assert _texts(ran) == ["There is right lung spot.", "There is bilateral lung spot."]
    assert ran.failures == [("final_check_failed", "contradiction")]


def _side_inconsistent() -> State:
    """AIR_LEAK right from the right lung, bilateral from the pleura: the rendered report
    writes both sentences and rule (b) fails it (CC-3), the expected cause of
    `final_check_failed`."""
    return state_with(
        ALL_ASSESSED,
        [
            entry("r", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
            entry("b", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.BILATERAL),
        ],
    )


def test_side_inconsistent_evidence_keeps_the_rendered_report(
    vocab: Vocabulary, graph: Graph
) -> None:
    state = _side_inconsistent()
    plan = plan_report(state, vocab)
    ran, _ = _check(vocab, graph, _with_report(state, *plan))

    assert _texts(ran) == [s.text for s in plan]
    assert ran.failures == [("final_check_failed", "contradiction")]
    assert ran.causes == [None]
    assert _fields(ran.state.report.final_check) == (True, True, False, True, True)  # type: ignore[union-attr]


def _other(entry_id: str, text: str, side: Side) -> EvidenceEntry:
    return entry(entry_id, "OTHER", A.PRESENT_DEFINITE, "pleura", side, other_text=text)


def test_rule_b_tells_different_other_findings_apart(vocab: Vocabulary, graph: Graph) -> None:
    """CC-2 (B2.22): rule (b) is keyed by (concept, OTHER text), as the writer groups."""
    state = state_with(
        ALL_ASSESSED,
        [_other("r", "rib notch", Side.RIGHT), _other("b", "skin fold", Side.BILATERAL)],
    )
    ran, _ = _check(vocab, graph, _with_report(state, *plan_report(state, vocab)))

    assert _texts(ran) == ["There is right rib notch.", "There is bilateral skin fold."]
    assert ran.codes == []
    assert ran.state.report.final_check.contradiction is True  # type: ignore[union-attr]


def test_rule_b_flags_one_other_text_written_one_sided_and_bilateral(
    vocab: Vocabulary, graph: Graph
) -> None:
    state = state_with(
        ALL_ASSESSED,
        [_other("r", "skin fold", Side.RIGHT), _other("b", "skin fold", Side.BILATERAL)],
    )
    ran, _ = _check(vocab, graph, _with_report(state, *plan_report(state, vocab)))

    assert ran.failures == [("final_check_failed", "contradiction")]


@pytest.mark.parametrize("variant", ["F2_flag_only", "F4_two_regenerations", "F1"])
def test_every_node_gets_the_single_variant(vocab: Vocabulary, graph: Graph, variant: str) -> None:
    """F2 and F4 are retired (I4 refuses them); a graph that reaches the runner unvalidated
    still gets F1: one review, no regeneration, no template."""
    state = _side_inconsistent()
    ran, _ = _check(vocab, graph, _with_report(state, *plan_report(state, vocab)), variant)

    assert ran.failures == [("final_check_failed", "contradiction")]


def test_without_a_report_the_node_raises(vocab: Vocabulary, graph: Graph) -> None:
    """GENERATE_REPORT always writes one, and I4 refuses a FINAL_CHECK before it; one in an
    unvalidated graph is an executor error, not a template fallback."""
    llm = ScriptedTextLLM()
    node = FinalCheckNode(id="final", type=NodeType.FINAL_CHECK, variant="F1_full")

    with pytest.raises(RuntimeError, match="no report"):
        run_node(vocab, graph, node, _side_inconsistent(), make_backends(text_llm=llm))
    assert llm.requests == []


def test_forced_template_writer_records_measured_results(vocab: Vocabulary) -> None:
    """§5.2 budget exhaustion: the executor's forced template is checked as in F1 (CC-1)."""
    pending = state_with(None, _side_inconsistent().evidence)
    written = standard_runners(vocab).forced_template.write(pending)

    assert written.report is not None
    assert written.report.source is ReportSource.TEMPLATE
    # regions still pending fail coverage; the two AIR_LEAK sentences fail rule (b)
    assert _fields(written.report.final_check) == (False, True, False, True, True)


# ---------------------------------------------------------------------------
# the advisory LLM review (V7-6): never changes the report
# ---------------------------------------------------------------------------


def test_an_llm_flag_keeps_the_report_and_is_logged(vocab: Vocabulary, graph: Graph) -> None:
    state = _normal()
    plan = plan_report(state, vocab)
    ran, _ = _check(vocab, graph, _with_report(state, *plan), flagged=True)

    assert _texts(ran) == [s.text for s in plan]
    assert ran.failures == [("contradiction_unresolved", "advisory LLM flag")]
    assert ran.state.report.final_check.contradiction is False  # type: ignore[union-attr]


def test_a_code_failure_and_an_llm_flag_are_both_logged(vocab: Vocabulary, graph: Graph) -> None:
    state = _side_inconsistent()
    ran, _ = _check(vocab, graph, _with_report(state, *plan_report(state, vocab)), flagged=True)

    assert ran.codes == ["final_check_failed", "contradiction_unresolved"]


# ---------------------------------------------------------------------------
# traceability of a sentence that joins an unsided entry (decision 0010)
# ---------------------------------------------------------------------------


def _air_leak(*entries) -> State:
    return state_with(ALL_ASSESSED, list(entries))


SIDED_INDETERMINATE = entry("s", "AIR_LEAK", A.INDETERMINATE, "lung_right", Side.RIGHT)
SIDED_DEFINITE = entry("s", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
UNSIDED_DEFINITE = entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA)
UNSIDED_INDETERMINATE = entry("u", "AIR_LEAK", A.INDETERMINATE, "pleura", Side.NA)


def test_joined_sentence_is_traced(vocab: Vocabulary, graph: Graph) -> None:
    state = _air_leak(SIDED_DEFINITE, UNSIDED_INDETERMINATE)
    joined = ReportSentence(text="There is right air leak.", entry_ids=["s", "u"], kind=F)
    ran, _ = _check(vocab, graph, _with_report(state, joined))

    assert ran.failures == []


@pytest.mark.integrity
def test_joining_a_more_certain_unsided_entry_is_untraced(vocab: Vocabulary, graph: Graph) -> None:
    state = _air_leak(SIDED_INDETERMINATE, UNSIDED_DEFINITE)
    joined = ReportSentence(text="Possible right air leak.", entry_ids=["s", "u"], kind=F)
    ran, _ = _check(vocab, graph, _with_report(state, joined))

    assert ran.failures == [("final_check_failed", "traceability")]


@pytest.mark.integrity
def test_joining_when_both_sides_are_written_is_untraced(vocab: Vocabulary, graph: Graph) -> None:
    left = entry("l", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_left", Side.LEFT)
    state = _air_leak(SIDED_DEFINITE, left, UNSIDED_DEFINITE)
    sentences = [
        ReportSentence(text="There is right air leak.", entry_ids=["s", "u"], kind=F),
        ReportSentence(text="There is left air leak.", entry_ids=["l"], kind=F),
    ]
    ran, _ = _check(vocab, graph, _with_report(state, *sentences))

    assert ran.failures == [("final_check_failed", "traceability")]


# ---------------------------------------------------------------------------
# the LLM review's reply (decision 0017, items 4 and 9)
# ---------------------------------------------------------------------------


def _review(vocab: Vocabulary, graph: Graph, reply: object) -> tuple[Ran, ScriptedTextLLM]:
    state = _normal()
    state = _with_report(state, *plan_report(state, vocab))
    llm = ScriptedTextLLM({TextLLMRole.FINAL_CHECK: [reply]})
    node = FinalCheckNode(id="final", type=NodeType.FINAL_CHECK, variant="F1_full")
    return run_node(vocab, graph, node, state, make_backends(text_llm=llm)), llm


def test_the_review_request_carries_its_generated_schema(vocab: Vocabulary, graph: Graph) -> None:
    from jsonschema import Draft202012Validator

    from chestxpg.executor.runners._final import FINAL_CHECK_SCHEMA

    _, llm = _review(vocab, graph, review(False))

    (request,) = llm.calls(TextLLMRole.FINAL_CHECK)
    assert request.template_id == "final_check:F1"
    assert request.output_schema == FINAL_CHECK_SCHEMA
    assert set(FINAL_CHECK_SCHEMA["properties"]) == {"contradiction", "sentence_indices", "reason"}
    Draft202012Validator(FINAL_CHECK_SCHEMA).validate(review(True, [1, 2]))
    assert "$defs" not in str(FINAL_CHECK_SCHEMA) and "$ref" not in str(FINAL_CHECK_SCHEMA)


def test_a_review_that_finds_no_contradiction_passes(vocab: Vocabulary, graph: Graph) -> None:
    ran, _ = _review(vocab, graph, review(False))

    assert ran.failures == []
    assert ran.state.report.final_check.contradiction is True  # type: ignore[union-attr]
    assert [c.parsed_output for c in ran.ctx.calls] == [review(False)]


def test_a_review_that_finds_one_flags_the_report(vocab: Vocabulary, graph: Graph) -> None:
    ran, _ = _review(vocab, graph, review(True, [2]))

    assert ran.codes == ["contradiction_unresolved"]
    assert ran.state.report.final_check.contradiction is False  # type: ignore[union-attr]


@pytest.mark.parametrize(
    "reply",
    [
        {"contradictions": ["x"]},  # the earlier shape
        {"contradiction": "yes", "sentence_indices": [], "reason": ""},
        {"sentence_indices": [1]},
    ],
)
def test_a_review_without_a_true_or_false_is_unparsed_and_flags_nothing(
    vocab: Vocabulary, graph: Graph, reply: dict
) -> None:
    ran, _ = _review(vocab, graph, reply)

    assert ran.codes == []
    assert ran.state.report.final_check.contradiction is True  # type: ignore[union-attr]
    assert [c.status for c in ran.ctx.calls] == ["parse_fail"]


# ---------------------------------------------------------------------------
# the code checks accept the 2026-11-19 sentences (decision 0010)
# ---------------------------------------------------------------------------


def _checked(state: State, vocab: Vocabulary, *sentences: ReportSentence) -> list[str]:
    from chestxpg.executor.runners._final import check_report

    _, failing = check_report(_with_report(state, *sentences), vocab)
    return failing


RIGHT_DEFINITE = entry("r", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
LEFT_DEFINITE = entry("l", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_left", Side.LEFT)
LEFT_INDETERMINATE = entry("l", "AIR_LEAK", A.INDETERMINATE, "lung_left", Side.LEFT)


def test_an_unsided_entry_cited_by_a_right_and_a_left_sentence_is_traced(
    vocab: Vocabulary,
) -> None:
    state = _air_leak(RIGHT_DEFINITE, LEFT_DEFINITE, UNSIDED_INDETERMINATE)
    sentences = [
        ReportSentence(text="There is right air leak.", entry_ids=["r", "u"], kind=F),
        ReportSentence(text="There is left air leak.", entry_ids=["l", "u"], kind=F),
    ]

    assert _checked(state, vocab, *sentences) == []


@pytest.mark.integrity
def test_both_sides_citing_an_unsided_entry_more_certain_than_one_is_untraced(
    vocab: Vocabulary,
) -> None:
    state = _air_leak(RIGHT_DEFINITE, LEFT_INDETERMINATE, UNSIDED_DEFINITE)
    sentences = [
        ReportSentence(text="There is right air leak.", entry_ids=["r", "u"], kind=F),
        ReportSentence(text="Possible left air leak.", entry_ids=["l", "u"], kind=F),
    ]

    assert _checked(state, vocab, *sentences) == ["traceability"]


@pytest.mark.integrity
def test_one_device_sentence_citing_both_sides_passes_every_code_check() -> None:
    from chestxpg.executor.runners._final import check_report
    from chestxpg.state import RegionState
    from chestxpg.vocab import load_vocabulary
    from tests.conftest import SPEC_VOCAB_PATH

    spec = load_vocabulary(SPEC_VOCAB_PATH)
    regions = {r: RegionState(status=RegionStatus.ASSESSED) for r in spec.region_ids()}
    devices = [
        entry("r", "SUPPORT_DEVICE", A.PRESENT_DEFINITE, "devices", Side.RIGHT),
        entry("l", "SUPPORT_DEVICE", A.PRESENT_DEFINITE, "devices", Side.LEFT),
    ]
    state = state_with({}, devices).model_copy(update={"regions": regions})
    planned = _with_report(state, *plan_report(state, spec))
    assert planned.report is not None
    (sentence,) = [s for s in planned.report.sentences if s.kind is F]
    assert sentence.entry_ids == ["r", "l"]

    checked, failing = check_report(planned, spec)
    assert failing == []
    assert checked.report is not None
    assert checked.report.final_check.traceability and checked.report.final_check.laterality


# ---------------------------------------------------------------------------
# FINAL_CHECK makes no model call (researcher decision 2026-11-19)
# ---------------------------------------------------------------------------

NO_REVIEW = "the final check still has its LLM review"


@pytest.mark.xfail(strict=True, reason=NO_REVIEW)
def test_the_final_check_makes_no_model_call(vocab: Vocabulary, graph: Graph) -> None:
    state = _normal()
    state = _with_report(state, *plan_report(state, vocab))
    llm = ScriptedTextLLM()
    node = FinalCheckNode(id="final", type=NodeType.FINAL_CHECK, variant="F1_full")
    ran = run_node(vocab, graph, node, state, make_backends(text_llm=llm))

    assert ran.ctx.calls == [] and llm.requests == []
    assert ran.failures == []
    assert _fields(ran.state.report.final_check) == (True, True, True, True, True)  # type: ignore[union-attr]


@pytest.mark.xfail(strict=True, reason=NO_REVIEW)
def test_contradiction_is_the_code_rules_alone() -> None:
    """No verdict from a review can be passed to the checks any more."""
    import inspect

    from chestxpg.executor.runners._final import check_report

    assert "flagged" not in inspect.signature(check_report).parameters
