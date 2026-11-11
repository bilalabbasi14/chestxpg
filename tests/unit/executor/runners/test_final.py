"""FINAL_CHECK runner, variants F1, F2, F4 (spec v0.7 §5.5, F3 removed by V7-5; R3;
decision 0010 answers 3 and 4)."""

import pytest

from chestxpg.backends.scripted import ScriptedTextLLM, sentences_reply
from chestxpg.backends.types import TextLLMRole
from chestxpg.enums import Assertion, RegionStatus, Side
from chestxpg.executor.runners import TemplateWriter, plan_report, standard_runners
from chestxpg.executor.scripted import make_backends, plan_writer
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
WORST = {"F1": 3, "F2": 1, "F4": 5}  # decision 0009 cost table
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
    writer: list | None = None,
    flagged: bool = False,
) -> tuple[Ran, ScriptedTextLLM]:
    llm = ScriptedTextLLM(
        {
            TextLLMRole.REPORT_WRITER: writer or [plan_writer(vocab)],  # writes the plan
            TextLLMRole.FINAL_CHECK: [review(flagged)],
        }
    )
    node = FinalCheckNode(id="final", type=NodeType.FINAL_CHECK, variant=variant)
    ran = run_node(vocab, graph, node, state, make_backends(text_llm=llm))
    assert len(ran.ctx.calls) <= WORST[variant[:2]]  # within the B5 worst case
    return ran, llm


def _texts(ran: Ran) -> list[str]:
    assert ran.state.report is not None
    return [s.text for s in ran.state.report.sentences]


def test_clean_report_passes_every_check(vocab: Vocabulary, graph: Graph) -> None:
    state = _normal()
    state = _with_report(state, *plan_report(state, vocab))
    ran, llm = _check(vocab, graph, state)

    assert ran.failures == []
    assert ran.state.report.sentences == state.report.sentences  # type: ignore[union-attr]
    result = ran.state.report.final_check  # type: ignore[union-attr]
    assert (
        result.coverage,
        result.traceability,
        result.contradiction,
        result.laterality,
        result.negative_provenance,
    ) == (True, True, True, True, True)
    assert len(llm.calls(TextLLMRole.FINAL_CHECK)) == 1
    assert llm.calls(TextLLMRole.REPORT_WRITER) == []


@pytest.mark.integrity
def test_unsupported_negative_is_removed_and_logged(vocab: Vocabulary, graph: Graph) -> None:
    """R3: a negative must trace to the absent entries of every asker."""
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


def _untraced_state(vocab: Vocabulary) -> tuple[State, ReportSentence]:
    state = state_with(
        ALL_ASSESSED, [entry("s", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)]
    )
    bad = ReportSentence(text="There is a large right lung spot.", entry_ids=["s"], kind=F)
    return _with_report(state, bad), bad


def test_untraced_sentence_is_regenerated(vocab: Vocabulary, graph: Graph) -> None:
    state, _ = _untraced_state(vocab)
    ran, llm = _check(vocab, graph, state)

    assert _texts(ran) == ["There is right lung spot."]
    assert len(llm.calls(TextLLMRole.REPORT_WRITER)) == 1
    assert ran.state.report.version == 2  # type: ignore[union-attr]
    assert [r.version for r in ran.state.report_versions] == [1, 2]
    assert ran.failures == []


@pytest.mark.parametrize(
    ("variant", "regenerations"),
    [("F1_full", 1), ("F4_two_regenerations", 2)],
)
def test_still_untraced_after_the_variants_limit_uses_the_template(
    vocab: Vocabulary, graph: Graph, variant: str, regenerations: int
) -> None:
    state, bad = _untraced_state(vocab)
    ran, llm = _check(vocab, graph, state, variant, writer=[sentences_reply([bad])])

    assert len(llm.calls(TextLLMRole.REPORT_WRITER)) == regenerations
    assert _texts(ran) == ["There is right lung spot."]  # the code template
    assert ran.codes == ["forced_template"]
    assert ran.causes == ["final_check"]


@pytest.mark.parametrize(
    "sentences",
    [
        # (b) the same concept written right and bilateral
        [
            ReportSentence(text="There is right lung spot.", entry_ids=["r"], kind=F),
            ReportSentence(text="There is bilateral lung spot.", entry_ids=["m"], kind=F),
        ],
    ],
)
def test_contradiction_rule_triggers_a_regeneration(
    vocab: Vocabulary, graph: Graph, sentences: list[ReportSentence]
) -> None:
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
    state = state_with(ALL_ASSESSED, [right, left, merged])
    ran, llm = _check(vocab, graph, _with_report(state, *sentences))

    assert len(llm.calls(TextLLMRole.REPORT_WRITER)) == 1
    assert _texts(ran) == ["There is bilateral lung spot."]


def _other(entry_id: str, text: str, side: Side) -> EvidenceEntry:
    return entry(entry_id, "OTHER", A.PRESENT_DEFINITE, "pleura", side, other_text=text)


def test_rule_b_tells_different_other_findings_apart(vocab: Vocabulary, graph: Graph) -> None:
    """CC-2 (B2.22): rule (b) is keyed by (concept, OTHER text), as the writer groups."""
    state = state_with(
        ALL_ASSESSED,
        [_other("r", "rib notch", Side.RIGHT), _other("b", "skin fold", Side.BILATERAL)],
    )
    ran, llm = _check(vocab, graph, _with_report(state, *plan_report(state, vocab)))

    assert _texts(ran) == ["There is right rib notch.", "There is bilateral skin fold."]
    assert llm.calls(TextLLMRole.REPORT_WRITER) == []
    assert ran.codes == []
    assert ran.state.report.final_check.contradiction is True  # type: ignore[union-attr]


def test_rule_b_flags_one_other_text_written_one_sided_and_bilateral(
    vocab: Vocabulary, graph: Graph
) -> None:
    state = state_with(
        ALL_ASSESSED,
        [_other("r", "skin fold", Side.RIGHT), _other("b", "skin fold", Side.BILATERAL)],
    )
    ran, llm = _check(vocab, graph, _with_report(state, *plan_report(state, vocab)))

    assert len(llm.calls(TextLLMRole.REPORT_WRITER)) == 1  # one regeneration, same plan
    assert ran.codes[0] == "forced_template"


# ---------------------------------------------------------------------------
# the code template's output is checked (CC-1, B2.21)
# ---------------------------------------------------------------------------


def _side_inconsistent() -> State:
    """AIR_LEAK right from the right lung, bilateral from the pleura: the template writes
    both sentences and rule (b) fails it (CC-3)."""
    return state_with(
        ALL_ASSESSED,
        [
            entry("r", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
            entry("b", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.BILATERAL),
        ],
    )


def _fields(result: FinalCheckResult | None) -> tuple[bool | None, ...]:
    assert result is not None
    return (
        result.coverage,
        result.traceability,
        result.contradiction,
        result.laterality,
        result.negative_provenance,
    )


def test_template_failing_a_check_is_kept_and_logged(vocab: Vocabulary, graph: Graph) -> None:
    state = _side_inconsistent()
    plan = plan_report(state, vocab)
    ran, llm = _check(vocab, graph, _with_report(state, *plan))

    assert _texts(ran) == [s.text for s in plan]  # no further fallback
    assert ran.failures == [
        ("forced_template", "still failing after regeneration"),
        ("template_check_failed", "contradiction"),
    ]
    assert ran.causes == ["final_check", None]
    assert _fields(ran.state.report.final_check) == (True, True, False, True, True)  # type: ignore[union-attr]
    assert len(llm.calls(TextLLMRole.FINAL_CHECK)) == 2  # the template is never LLM-reviewed


@pytest.mark.parametrize("variant", ["F1_full", "F4_two_regenerations"])
def test_passing_template_records_the_measured_results(
    vocab: Vocabulary, graph: Graph, variant: str
) -> None:
    state, bad = _untraced_state(vocab)
    ran, _ = _check(vocab, graph, state, variant, writer=[sentences_reply([bad])])

    assert ran.codes == ["forced_template"]
    assert _fields(ran.state.report.final_check) == (True, True, True, True, True)  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# F2: no regeneration; the checked code template when a code check fails (V7-4, B2.5)
# ---------------------------------------------------------------------------

F2_GIVE_UP = ("forced_template", "still failing (F2: no regeneration)")


def test_f2_replaces_a_failing_report_with_the_checked_template(
    vocab: Vocabulary, graph: Graph
) -> None:
    state, _ = _untraced_state(vocab)
    ran, llm = _check(vocab, graph, state, "F2")

    assert llm.calls(TextLLMRole.REPORT_WRITER) == []  # no regeneration
    assert _texts(ran) == ["There is right lung spot."]  # the code template keeps the finding
    assert ran.state.report.source is ReportSource.TEMPLATE  # type: ignore[union-attr]
    assert ran.failures == [F2_GIVE_UP]
    assert ran.causes == ["final_check"]
    assert _fields(ran.state.report.final_check) == (True, True, True, True, True)  # type: ignore[union-attr]
    assert len(llm.calls(TextLLMRole.FINAL_CHECK)) == 1  # the template is never LLM-reviewed


def test_f2_never_deletes_finding_sentences(vocab: Vocabulary, graph: Graph) -> None:
    """V7-4: removing a failing sentence would turn a writer fault into an omission error;
    the template writes every finding of the evidence."""
    state = state_with(
        ALL_ASSESSED,
        [
            entry("s", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
            entry("f", "PLEURAL_FLUID", A.PRESENT_PROBABLE, "pleura", Side.LEFT),
        ],
    )
    (fluid,) = [x for x in plan_report(state, vocab) if x.entry_ids == ["f"]]
    bad = ReportSentence(text="There is a large right lung spot.", entry_ids=["s"], kind=F)
    ran, _ = _check(vocab, graph, _with_report(state, fluid, bad), "F2")

    template = TemplateWriter(vocab).write(state).report
    assert template is not None
    assert _texts(ran) == [x.text for x in template.sentences]
    assert {"s", "f"} <= {i for x in ran.state.report.sentences for i in x.entry_ids}  # type: ignore[union-attr]


def test_f2_template_failing_a_check_is_kept_and_logged(vocab: Vocabulary, graph: Graph) -> None:
    """CC-1: the template is checked as in F1; a failing check keeps it and is logged."""
    state = _side_inconsistent()
    plan = plan_report(state, vocab)
    ran, llm = _check(vocab, graph, _with_report(state, *plan), "F2")

    assert _texts(ran) == [x.text for x in plan]  # the template writes the same sentences
    assert ran.failures == [F2_GIVE_UP, ("template_check_failed", "contradiction")]
    assert ran.causes == ["final_check", None]
    assert _fields(ran.state.report.final_check) == (True, True, False, True, True)  # type: ignore[union-attr]
    assert llm.calls(TextLLMRole.REPORT_WRITER) == []
    assert len(llm.calls(TextLLMRole.FINAL_CHECK)) == 1


def test_f2_keeps_a_report_only_the_llm_review_flags(vocab: Vocabulary, graph: Graph) -> None:
    """As in F1 (V7-6): a regeneration could not clear an LLM-only flag."""
    state = _normal()
    plan = plan_report(state, vocab)
    ran, llm = _check(vocab, graph, _with_report(state, *plan), "F2", flagged=True)

    assert _texts(ran) == [x.text for x in plan]
    assert ran.codes == ["contradiction_unresolved"]
    assert ran.state.report.source is ReportSource.WRITER  # type: ignore[union-attr]
    assert ran.state.report.final_check.contradiction is False  # type: ignore[union-attr]
    assert llm.calls(TextLLMRole.REPORT_WRITER) == []


def test_f2_repair_still_removes_an_unsupported_negative(vocab: Vocabulary, graph: Graph) -> None:
    """The R3 repair is a code repair as in F1: the report is repaired, not replaced."""
    state = _normal()
    bogus = ReportSentence(text="No lung spot.", entry_ids=["n1"], kind=SentenceKind.NEGATIVE)
    ran, _ = _check(vocab, graph, _with_report(state, *plan_report(state, vocab), bogus), "F2")

    assert "No lung spot." not in _texts(ran)
    assert ran.codes == ["unsupported_negative"]
    assert ran.state.report.source is ReportSource.WRITER  # type: ignore[union-attr]
    assert ran.state.report.final_check.negative_provenance is False  # type: ignore[union-attr]


def test_template_after_an_unusable_regeneration_is_checked(
    vocab: Vocabulary, graph: Graph
) -> None:
    state = _side_inconsistent()
    ran, _ = _check(
        vocab, graph, _with_report(state, *plan_report(state, vocab)), writer=[{"nope": 1}]
    )

    assert ran.failures == [
        ("forced_template", "regeneration unusable"),
        ("template_check_failed", "contradiction"),
    ]
    assert ran.state.report.final_check.contradiction is False  # type: ignore[union-attr]


def test_template_without_a_report_to_check_is_checked(vocab: Vocabulary, graph: Graph) -> None:
    ran, llm = _check(vocab, graph, _side_inconsistent())

    assert ran.codes == ["forced_template", "template_check_failed"]
    assert _fields(ran.state.report.final_check) == (True, True, False, True, True)  # type: ignore[union-attr]
    assert llm.requests == []


def test_template_report_gets_the_code_checks_only(vocab: Vocabulary, graph: Graph) -> None:
    """CC-1: the writer's template fallback reaches FINAL_CHECK as a template report: code
    checks only, no LLM review, no regeneration; a failing check keeps it and is logged."""
    state = TemplateWriter(vocab).write(_side_inconsistent())
    plan = [s.text for s in plan_report(state, vocab)]
    ran, llm = _check(vocab, graph, state, flagged=True)

    assert llm.requests == []
    assert _texts(ran) == plan
    assert ran.failures == [("template_check_failed", "contradiction")]
    assert _fields(ran.state.report.final_check) == (True, True, False, True, True)  # type: ignore[union-attr]
    assert ran.state.report.source == "template"  # type: ignore[union-attr]
    assert len(ran.state.report_versions) == 1


def test_passing_template_report_records_its_results_without_calls(
    vocab: Vocabulary, graph: Graph
) -> None:
    state = TemplateWriter(vocab).write(_normal())
    ran, llm = _check(vocab, graph, state, "F4_two_regenerations")

    assert llm.requests == []
    assert ran.failures == []
    assert _fields(ran.state.report.final_check) == (True, True, True, True, True)  # type: ignore[union-attr]


def test_forced_template_writer_records_measured_results(vocab: Vocabulary) -> None:
    """§5.2 budget exhaustion: the executor's forced template is checked as in F1."""
    pending = state_with(None, _side_inconsistent().evidence)
    written = standard_runners(vocab).forced_template.write(pending)

    assert written.report is not None
    # regions still pending fail coverage; the two AIR_LEAK sentences fail rule (b)
    assert _fields(written.report.final_check) == (False, True, False, True, True)


def test_llm_contradiction_that_regeneration_cannot_clear(vocab: Vocabulary, graph: Graph) -> None:
    """Answer 4: an identical regeneration ends the loop; the report is kept and the flag
    is logged as contradiction_unresolved, not forced_template."""
    state = _normal()
    state = _with_report(state, *plan_report(state, vocab))
    ran, llm = _check(
        vocab,
        graph,
        state,
        "F4_two_regenerations",
        flagged=True,
    )

    assert len(llm.calls(TextLLMRole.REPORT_WRITER)) == 1  # stopped at the identical version
    assert _texts(ran) == [s.text for s in state.report.sentences]  # type: ignore[union-attr]
    assert ran.codes == ["contradiction_unresolved"]
    assert ran.state.report.final_check.contradiction is False  # type: ignore[union-attr]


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
    ran, llm = _check(vocab, graph, _with_report(state, joined))

    assert ran.failures == [] and llm.calls(TextLLMRole.REPORT_WRITER) == []


@pytest.mark.integrity
def test_joining_a_more_certain_unsided_entry_is_untraced(vocab: Vocabulary, graph: Graph) -> None:
    state = _air_leak(SIDED_INDETERMINATE, UNSIDED_DEFINITE)
    joined = ReportSentence(text="Possible right air leak.", entry_ids=["s", "u"], kind=F)
    ran, llm = _check(vocab, graph, _with_report(state, joined))

    assert len(llm.calls(TextLLMRole.REPORT_WRITER)) == 1  # regenerated
    assert _texts(ran) == ["Possible right air leak.", "There is air leak."]


@pytest.mark.integrity
def test_joining_when_both_sides_are_written_is_untraced(vocab: Vocabulary, graph: Graph) -> None:
    left = entry("l", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_left", Side.LEFT)
    state = _air_leak(SIDED_DEFINITE, left, UNSIDED_DEFINITE)
    sentences = [
        ReportSentence(text="There is right air leak.", entry_ids=["s", "u"], kind=F),
        ReportSentence(text="There is left air leak.", entry_ids=["l"], kind=F),
    ]
    ran, llm = _check(vocab, graph, _with_report(state, *sentences))

    assert len(llm.calls(TextLLMRole.REPORT_WRITER)) == 1
    assert _texts(ran) == [
        "There is right air leak.",
        "There is left air leak.",
        "There is air leak.",
    ]


# ---------------------------------------------------------------------------
# the LLM review's reply (decision 0017, items 4 and 9)
# ---------------------------------------------------------------------------


def _review(vocab: Vocabulary, graph: Graph, reply: object) -> tuple[Ran, ScriptedTextLLM]:
    state = _normal()
    state = _with_report(state, *plan_report(state, vocab))
    llm = ScriptedTextLLM(
        {TextLLMRole.REPORT_WRITER: [plan_writer(vocab)], TextLLMRole.FINAL_CHECK: [reply]}
    )
    node = FinalCheckNode(id="final", type=NodeType.FINAL_CHECK, variant="F2")
    return run_node(vocab, graph, node, state, make_backends(text_llm=llm)), llm


def test_the_review_request_carries_its_generated_schema(vocab: Vocabulary, graph: Graph) -> None:
    from jsonschema import Draft202012Validator

    from chestxpg.executor.runners._final import FINAL_CHECK_SCHEMA

    _, llm = _review(vocab, graph, review(False))

    (request,) = llm.calls(TextLLMRole.FINAL_CHECK)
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
