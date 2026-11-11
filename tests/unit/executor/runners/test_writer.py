"""GENERATE_REPORT runner and the code template writer (spec §4.5 lexicon, R5; §5.1;
decisions 0005, 0010 answer 3)."""

import pytest

from chestxpg.backends.scripted import UNPARSABLE, ScriptedTextLLM, sentences_reply
from chestxpg.backends.types import TextLLMRole
from chestxpg.enums import Assertion, RegionStatus, Side, Zone
from chestxpg.executor.runners import TemplateWriter, plan_report
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph
from chestxpg.state import SentenceKind, State
from chestxpg.vocab import Vocabulary
from tests.unit.executor.runners.conftest import Ran, entry, node_of, run_node, state_with

A = Assertion
ASSESSED = {r: RegionStatus.ASSESSED for r in ["lung_right", "lung_left", "pleura", "heart"]}


def _texts(state: State, vocab: Vocabulary) -> list[str]:
    return [s.text for s in plan_report(state, vocab)]


def _normal() -> State:
    """Every region read, every pertinent-negative question answered absent."""
    regions = {r: RegionStatus.ASSESSED for r in ASSESSED}
    state = state_with(regions)
    evidence = [
        entry("n1", "AIR_LEAK", A.ABSENT, "lung_right", Side.RIGHT),
        entry("n2", "AIR_LEAK", A.ABSENT, "lung_left", Side.LEFT),
        entry("n3", "AIR_LEAK", A.ABSENT, "pleura", Side.NA),
        entry("n4", "PLEURAL_FLUID", A.ABSENT, "pleura", Side.NA),
        entry("n5", "BIG_HEART", A.ABSENT, "heart", Side.NA),
    ]
    state.evidence = evidence
    queried = {
        "lung_right": ["LUNG_SPOT", "AIR_LEAK", "OTHER"],
        "lung_left": ["LUNG_SPOT", "AIR_LEAK", "OTHER"],
        "pleura": ["PLEURAL_FLUID", "AIR_LEAK", "OTHER"],
        "heart": ["BIG_HEART", "OTHER"],
    }
    state.regions = {
        r: s.model_copy(update={"queried_concepts": queried[r]}) for r, s in state.regions.items()
    }
    return state


# ---------------------------------------------------------------------------
# lexicon rendering
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("concept", "assertion", "side", "zone", "text"),
    [
        (
            "LUNG_SPOT",
            A.PRESENT_DEFINITE,
            Side.RIGHT,
            Zone.UPPER,
            "There is right lung spot in the upper zone.",
        ),
        ("LUNG_SPOT", A.PRESENT_PROBABLE, Side.BILATERAL, Zone.NA, "Probable bilateral lung spot."),
        ("LUNG_SPOT", A.INDETERMINATE, Side.LEFT, Zone.DIFFUSE, "Possible left lung spot."),
        ("BIG_HEART", A.PRESENT_DEFINITE, Side.NA, Zone.NA, "There is big heart."),
        ("PLEURAL_FLUID", A.PRESENT_DEFINITE, Side.MIDLINE, Zone.NA, "There is pleural fluid."),
    ],
)
def test_findings_are_rendered_with_the_lexicon(
    vocab: Vocabulary, concept: str, assertion: Assertion, side: Side, zone: Zone, text: str
) -> None:
    region = {"LUNG_SPOT": "lung_right", "BIG_HEART": "heart", "PLEURAL_FLUID": "pleura"}[concept]
    state = state_with(ASSESSED, [entry("e", concept, assertion, region, side, zone=zone)])

    (sentence,) = plan_report(state, vocab)
    assert (sentence.text, sentence.kind, sentence.entry_ids) == (text, SentenceKind.FINDING, ["e"])


@pytest.mark.parametrize(
    ("assertion", "text"),
    [
        (A.PRESENT_DEFINITE, "There is right small calcified granuloma."),
        (A.INDETERMINATE, "Possible right small calcified granuloma."),
    ],
)
def test_other_is_rendered_with_its_text(
    vocab: Vocabulary, assertion: Assertion, text: str
) -> None:
    other = entry(
        "o", "OTHER", assertion, "lung_right", Side.RIGHT, other_text="small calcified granuloma"
    )

    assert _texts(state_with(ASSESSED, [other]), vocab) == [text]


# ---------------------------------------------------------------------------
# writer rules
# ---------------------------------------------------------------------------


def test_merged_entry_is_written_instead_of_its_sources(vocab: Vocabulary) -> None:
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
    (sentence,) = plan_report(state_with(ASSESSED, [right, left, merged]), vocab)

    assert (sentence.text, sentence.entry_ids) == ("There is bilateral lung spot.", ["m"])


def test_same_concept_and_side_from_several_regions_is_written_once(vocab: Vocabulary) -> None:
    lung = entry("l1", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    pleura = entry("p1", "AIR_LEAK", A.PRESENT_PROBABLE, "pleura", Side.RIGHT)
    (sentence,) = plan_report(state_with(ASSESSED, [lung, pleura]), vocab)

    assert sentence.entry_ids == ["l1", "p1"]
    assert sentence.text == "Probable right air leak."  # the less certain of the two


def test_limitation_sentence_for_every_not_assessed_region(vocab: Vocabulary) -> None:
    state = state_with(
        {**ASSESSED, "heart": RegionStatus.NOT_ASSESSED, "pleura": RegionStatus.NOT_ASSESSED}
    )
    limitations = [s for s in plan_report(state, vocab) if s.kind is SentenceKind.LIMITATION]

    assert [(s.region, s.text, s.entry_ids) for s in limitations] == [
        ("pleura", "The pleural spaces are not adequately assessed.", []),
        ("heart", "The heart is not adequately assessed.", []),
    ]


@pytest.mark.integrity
def test_normal_study_states_each_pertinent_negative_once(vocab: Vocabulary) -> None:
    sentences = plan_report(_normal(), vocab)

    assert [(s.text, s.kind, s.entry_ids) for s in sentences] == [
        ("No air leak.", SentenceKind.NEGATIVE, ["n1", "n2", "n3"]),  # three askers, once
        ("No pleural fluid.", SentenceKind.NEGATIVE, ["n4"]),
        ("No big heart.", SentenceKind.NEGATIVE, ["n5"]),
    ]


@pytest.mark.integrity
def test_r5_never_writes_no_finding(vocab: Vocabulary) -> None:
    for state in [_normal(), state_with(ASSESSED)]:
        text = " ".join(_texts(state, vocab)).lower()
        assert "no finding" not in text and "no acute" not in text


def test_negative_blocked_by_a_finding_elsewhere(vocab: Vocabulary) -> None:
    state = _normal()
    state.evidence = [*state.evidence, entry("x", "AIR_LEAK", A.INDETERMINATE, "pleura", Side.LEFT)]

    texts = _texts(state, vocab)
    assert "No air leak." not in texts and "Possible left air leak." in texts


def test_canonical_order_findings_negatives_limitations(vocab: Vocabulary) -> None:
    state = _normal()
    state.evidence = [
        *state.evidence,
        entry("x", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_left", Side.LEFT),
    ]
    state.regions = {
        **state.regions,
        "heart": state.regions["heart"].model_copy(update={"status": RegionStatus.NOT_ASSESSED}),
    }

    kinds = [s.kind for s in plan_report(state, vocab)]
    assert kinds == sorted(
        kinds, key=[SentenceKind.FINDING, SentenceKind.NEGATIVE, SentenceKind.LIMITATION].index
    )


# ---------------------------------------------------------------------------
# the runner: TextLLM writer, template fallback, report versions
# ---------------------------------------------------------------------------


def _write(
    vocab: Vocabulary, graph: Graph, state: State, script: list
) -> tuple[Ran, ScriptedTextLLM]:
    llm = ScriptedTextLLM({TextLLMRole.REPORT_WRITER: script})
    node = node_of(graph, "generate")
    return run_node(vocab, graph, node, state, make_backends(text_llm=llm)), llm


def test_writer_reply_becomes_the_report(vocab: Vocabulary, graph: Graph) -> None:
    state = _normal()
    planned = plan_report(state, vocab)
    ran, llm = _write(vocab, graph, state, [sentences_reply(list(reversed(planned)))])

    report = ran.state.report
    assert report is not None and report.version == 1
    assert [s.text for s in report.sentences] == [s.text for s in reversed(planned)]  # its order
    assert report.text == " ".join(s.text for s in reversed(planned))
    assert ran.state.report_versions == [report]
    (request,) = llm.calls(TextLLMRole.REPORT_WRITER)
    assert request.template_id == "report_writer_v1"
    assert {e.entry_id for e in request.evidence} == {"n1", "n2", "n3", "n4", "n5"}
    assert ran.failures == []


def test_writer_sees_only_what_section_5_1_allows(vocab: Vocabulary, graph: Graph) -> None:
    state = _normal()
    state.evidence = [
        *state.evidence,
        entry("np", "LUNG_SPOT", A.ABSENT, "lung_right", Side.RIGHT),
    ]  # not pertinent
    state.regions = {
        **state.regions,
        "heart": state.regions["heart"].model_copy(update={"status": RegionStatus.NOT_ASSESSED}),
    }
    _, llm = _write(vocab, graph, state, [{"sentences": []}])
    (request,) = llm.calls(TextLLMRole.REPORT_WRITER)

    assert "np" not in {e.entry_id for e in request.evidence}
    assert request.not_assessed_regions == ["heart"]


def test_the_writer_is_given_the_planned_sentences(vocab: Vocabulary, graph: Graph) -> None:
    """Decision 0017 item 3 (i), T2: the writer orders the planned sentences; it does not
    render entries."""
    state = _normal()
    _, llm = _write(vocab, graph, state, [{"sentences": []}])

    (request,) = llm.calls(TextLLMRole.REPORT_WRITER)
    assert request.planned_sentences == plan_report(state, vocab)


def test_the_writer_s_schema_is_generated_from_the_sentence_model(
    vocab: Vocabulary, graph: Graph
) -> None:
    """Decision 0017 item 3 (iii): injected, never hand-written; a reply of the plan
    validates against it."""
    from jsonschema import Draft202012Validator

    from chestxpg.executor.runners._writer import WRITER_SCHEMA

    state = _normal()
    _, llm = _write(vocab, graph, state, [{"sentences": []}])

    (request,) = llm.calls(TextLLMRole.REPORT_WRITER)
    assert request.output_schema == WRITER_SCHEMA
    Draft202012Validator(WRITER_SCHEMA).validate(sentences_reply(plan_report(state, vocab)))


def test_unparsable_writer_reply_falls_back_to_the_template(
    vocab: Vocabulary, graph: Graph
) -> None:
    state = _normal()
    ran, _ = _write(vocab, graph, state, [UNPARSABLE])

    assert ran.state.report is not None
    assert [s.text for s in ran.state.report.sentences] == _texts(state, vocab)
    assert ran.codes == ["forced_template"]
    assert ran.causes == ["writer"]


def test_report_source_says_who_wrote_the_report(vocab: Vocabulary, graph: Graph) -> None:
    state = _normal()
    by_llm, _ = _write(vocab, graph, state, [sentences_reply(plan_report(state, vocab))])
    fallback, _ = _write(vocab, graph, state, [UNPARSABLE])

    assert by_llm.state.report is not None and by_llm.state.report.source == "writer"
    assert fallback.state.report is not None and fallback.state.report.source == "template"
    written = TemplateWriter(vocab).write(state).report
    assert written is not None and written.source == "template"


def test_template_writer_writes_the_plan_without_calls(vocab: Vocabulary) -> None:
    state = _normal()
    written = TemplateWriter(vocab).write(state)

    assert written.report is not None
    assert [s.text for s in written.report.sentences] == _texts(state, vocab)
    assert written.report_versions == [written.report]
    assert state.report is None  # input unchanged


def test_unsided_entry_joins_the_sided_sentence_of_its_concept(vocab: Vocabulary) -> None:
    """A yes/no "present" from the pleura (side n/a) and a right-sided finding are one
    statement, not "There is right air leak." plus "There is air leak."."""
    sided = entry("s", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    unsided = entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA)
    (sentence,) = plan_report(state_with(ASSESSED, [unsided, sided]), vocab)

    assert (sentence.text, sentence.entry_ids) == ("There is right air leak.", ["s", "u"])


# ---------------------------------------------------------------------------
# when an unsided entry joins a sided sentence (decision 0010)
# ---------------------------------------------------------------------------


def _plan(*entries) -> list[tuple[str, list[str]]]:
    from chestxpg.vocab import load_vocabulary
    from tests.unit.executor.runners.conftest import VOCAB_PATH

    vocab = load_vocabulary(VOCAB_PATH)
    return [(s.text, s.entry_ids) for s in plan_report(state_with(ASSESSED, list(entries)), vocab)]


@pytest.mark.integrity
def test_less_certain_unsided_entry_joins_and_the_sided_assertion_is_stated() -> None:
    sided = entry("s", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    unsided = entry("u", "AIR_LEAK", A.INDETERMINATE, "pleura", Side.NA)

    assert _plan(sided, unsided) == [("There is right air leak.", ["s", "u"])]


@pytest.mark.integrity
def test_more_certain_unsided_entry_is_written_separately() -> None:
    """The sentence never states more certainty than its sided read supports."""
    sided = entry("s", "AIR_LEAK", A.INDETERMINATE, "lung_right", Side.RIGHT)
    unsided = entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA)

    assert _plan(sided, unsided) == [
        ("Possible right air leak.", ["s"]),
        ("There is air leak.", ["u"]),
    ]


@pytest.mark.integrity
def test_unsided_entry_with_a_right_and_a_left_sentence_is_written_separately() -> None:
    right = entry("r", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    left = entry("l", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_left", Side.LEFT)
    unsided = entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA)

    assert _plan(right, left, unsided) == [
        ("There is right air leak.", ["r"]),
        ("There is left air leak.", ["l"]),
        ("There is air leak.", ["u"]),
    ]


def test_unsided_entry_joins_a_single_bilateral_sentence() -> None:
    merged = entry(
        "m",
        "LUNG_SPOT",
        A.PRESENT_PROBABLE,
        "lung_right",
        Side.BILATERAL,
        call_id=None,
        derived_from=["x", "y"],
    )
    unsided = entry("u", "LUNG_SPOT", A.INDETERMINATE, "lung_left", Side.NA)

    assert _plan(merged, unsided) == [("Probable bilateral lung spot.", ["m", "u"])]


def test_unsided_entries_on_their_own_take_the_less_certain_assertion() -> None:
    a = entry("a", "BIG_HEART", A.PRESENT_DEFINITE, "heart", Side.NA)
    b = entry("b", "BIG_HEART", A.PRESENT_PROBABLE, "heart", Side.NA)

    assert _plan(a, b) == [("Probable big heart.", ["a", "b"])]


@pytest.mark.parametrize(
    "entries",
    [
        # more certain unsided entry (a variant kept the reads, e.g. V2)
        [
            entry("s", "AIR_LEAK", A.INDETERMINATE, "lung_right", Side.RIGHT),
            entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA),
        ],
        # a right and a left sentence
        [
            entry("r", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
            entry("l", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_left", Side.LEFT),
            entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA),
        ],
    ],
)
def test_separate_unsided_sentence_is_logged(
    vocab: Vocabulary, graph: Graph, entries: list
) -> None:
    state = state_with(ASSESSED, entries)
    ran, _ = _write(vocab, graph, state, [UNPARSABLE])  # template path
    llm_ran, _ = _write(vocab, graph, state, [{"sentences": []}])  # writer path

    for result in (ran.state, llm_ran.state):
        (logged,) = [c for c in result.conflicts if c.type == "unsided_written_separately"]
        assert logged.entry_ids == ["u"]
    assert "There is air leak." in [s.text for s in ran.state.report.sentences]  # type: ignore[union-attr]


def test_joined_or_lone_unsided_entries_are_not_logged(vocab: Vocabulary, graph: Graph) -> None:
    joined = [
        entry("s", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
        entry("u", "AIR_LEAK", A.INDETERMINATE, "pleura", Side.NA),
    ]
    lone = [entry("h", "BIG_HEART", A.PRESENT_DEFINITE, "heart", Side.NA)]
    for entries in (joined, lone):
        ran, _ = _write(vocab, graph, state_with(ASSESSED, entries), [{"sentences": []}])
        assert ran.state.conflicts == []


def test_template_writer_logs_once(vocab: Vocabulary) -> None:
    state = state_with(
        ASSESSED,
        [
            entry("s", "AIR_LEAK", A.INDETERMINATE, "lung_right", Side.RIGHT),
            entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA),
        ],
    )
    twice = TemplateWriter(vocab).write(TemplateWriter(vocab).write(state))

    assert len([c for c in twice.conflicts if c.type == "unsided_written_separately"]) == 1


# ---------------------------------------------------------------------------
# region only on limitation sentences (decision 0017 amendment 2026-11-12)
# ---------------------------------------------------------------------------


def _with_a_finding() -> State:
    state = _normal()
    state.evidence = [
        *state.evidence,
        entry("f1", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT, zone=Zone.UPPER),
    ]
    state.regions = {
        **state.regions,
        "heart": state.regions["heart"].model_copy(update={"status": RegionStatus.NOT_ASSESSED}),
    }
    return state


def test_a_region_on_a_finding_or_negative_sentence_is_ignored(
    vocab: Vocabulary, graph: Graph
) -> None:
    """The first smoke test: the writer copied each finding's listed region into its
    sentence, and the whole reply was refused."""
    state = _with_a_finding()
    planned = plan_report(state, vocab)
    kinds = {s.kind for s in planned}
    assert kinds == {SentenceKind.FINDING, SentenceKind.NEGATIVE, SentenceKind.LIMITATION}
    reply = sentences_reply(planned)
    for sentence in reply["sentences"]:
        sentence.setdefault("region", "lung_right")  # a limitation keeps its own

    ran, _ = _write(vocab, graph, state, [reply])

    assert ran.failures == []
    report = ran.state.report
    assert report is not None and report.source == "writer"
    assert [s.text for s in report.sentences] == [s.text for s in planned]
    assert [s.region for s in report.sentences] == [s.region for s in planned]


def test_the_writer_s_schema_allows_a_region_only_on_a_limitation() -> None:
    from jsonschema import Draft202012Validator

    from chestxpg.executor.runners._writer import WRITER_SCHEMA

    validator = Draft202012Validator(WRITER_SCHEMA)
    finding = {"text": "A.", "entry_ids": ["e1"], "kind": "finding"}
    limitation = {"text": "B.", "entry_ids": [], "kind": "limitation", "region": "heart"}

    assert validator.is_valid({"sentences": [finding, limitation]})
    assert not validator.is_valid({"sentences": [finding | {"region": "heart"}]})
    assert not validator.is_valid({"sentences": [{**finding, "kind": "negative", "region": "x"}]})
    assert not validator.is_valid({"sentences": [{**limitation, "region": None}]})
    assert not validator.is_valid(
        {"sentences": [{k: v for k, v in limitation.items() if k != "region"}]}
    )


def test_the_writer_s_schema_is_flat() -> None:
    """No $defs or $ref: the model echoed the $defs block into its reply."""
    import json

    from chestxpg.executor.runners._writer import WRITER_SCHEMA

    text = json.dumps(WRITER_SCHEMA)
    assert "$defs" not in text and "$ref" not in text
    branches = WRITER_SCHEMA["properties"]["sentences"]["items"]["anyOf"]
    kinds = sorted(v for b in branches for v in b["properties"]["kind"]["enum"])
    assert kinds == sorted(k.value for k in SentenceKind)
