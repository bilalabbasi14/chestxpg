"""GENERATE_REPORT: the report rendered in code (spec v0.7.3 W-1; §4.5 lexicon, R5; §5.1;
decisions 0005, 0010). No model call: `plan_report`, the vocabulary lexicon and a fixed
section order (findings by region in the coverage-list order, then negatives, then
limitations)."""

import pytest

from chestxpg.backends.scripted import ScriptedTextLLM
from chestxpg.enums import Assertion, RegionStatus, Side, Zone
from chestxpg.executor.runners import TemplateWriter, plan_report
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph
from chestxpg.state import EvidenceEntry, ReportSource, SentenceKind, State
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


# ---------------------------------------------------------------------------
# the fixed section order (spec v0.7.3 W-1 §2.1)
# ---------------------------------------------------------------------------


def test_sections_are_findings_then_negatives_then_limitations(vocab: Vocabulary) -> None:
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
    assert set(kinds) == set(SentenceKind)


def test_findings_are_grouped_by_region_in_the_coverage_list_order(vocab: Vocabulary) -> None:
    """The vocabulary's region order (lung_right, lung_left, pleura, heart here), not the
    order the evidence was recorded in."""
    state = state_with(
        ASSESSED,
        [
            entry("h", "BIG_HEART", A.PRESENT_DEFINITE, "heart", Side.NA),
            entry("p", "PLEURAL_FLUID", A.PRESENT_DEFINITE, "pleura", Side.LEFT),
            entry("l", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_left", Side.LEFT),
            entry("r", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
        ],
    )

    assert [s.entry_ids for s in plan_report(state, vocab)] == [["r"], ["l"], ["p"], ["h"]]
    assert vocab.region_ids() == ["lung_right", "lung_left", "pleura", "heart"]


def test_a_finding_from_several_regions_comes_under_the_first_of_them(vocab: Vocabulary) -> None:
    """One sentence for a concept and side read in two regions: its section is the first of
    their regions in the coverage-list order."""
    state = state_with(
        ASSESSED,
        [
            entry("s", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_left", Side.LEFT),
            entry("p", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.RIGHT),
            entry("r", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
        ],
    )

    assert [s.entry_ids for s in plan_report(state, vocab)] == [["p", "r"], ["s"]]


def test_within_a_region_findings_keep_the_evidence_order(vocab: Vocabulary) -> None:
    spot = entry("s", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    leak = entry("a", "AIR_LEAK", A.INDETERMINATE, "lung_right", Side.RIGHT)

    assert [s.entry_ids for s in plan_report(state_with(ASSESSED, [spot, leak]), vocab)] == [
        ["s"],
        ["a"],
    ]
    assert [s.entry_ids for s in plan_report(state_with(ASSESSED, [leak, spot]), vocab)] == [
        ["a"],
        ["s"],
    ]


def _by_region(entries: list[EvidenceEntry], regions: list[str]) -> list[EvidenceEntry]:
    """`entries` recorded region by region in `regions` order, as a graph reading the
    regions in that order records them."""
    return [e for r in regions for e in entries if e.region == r]


def test_the_order_does_not_depend_on_the_graph_s_region_order(vocab: Vocabulary) -> None:
    """Evolution may reorder the region reads (E4); the report's order stays the same."""
    entries = [
        entry("r", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
        entry("a", "AIR_LEAK", A.INDETERMINATE, "lung_right", Side.RIGHT),
        entry("l", "LUNG_SPOT", A.PRESENT_PROBABLE, "lung_left", Side.LEFT),
        entry("p", "PLEURAL_FLUID", A.PRESENT_DEFINITE, "pleura", Side.BILATERAL),
        entry("h", "BIG_HEART", A.PRESENT_DEFINITE, "heart", Side.NA),
    ]
    seed_order = _by_region(entries, ["lung_right", "lung_left", "pleura", "heart"])
    heart_first = _by_region(entries, ["heart", "pleura", "lung_left", "lung_right"])
    regions = {**ASSESSED, "pleura": RegionStatus.NOT_ASSESSED}

    first = plan_report(state_with(regions, seed_order), vocab)
    second = plan_report(state_with(regions, heart_first), vocab)

    assert first == second
    assert [s.entry_ids for s in first if s.kind is SentenceKind.FINDING] == [
        ["r"],
        ["a"],
        ["l"],
        ["p"],
        ["h"],
    ]


def test_limitations_follow_the_coverage_list_order(vocab: Vocabulary) -> None:
    state = state_with(
        {**ASSESSED, "heart": RegionStatus.NOT_ASSESSED, "lung_right": RegionStatus.NOT_ASSESSED}
    )

    assert [s.region for s in plan_report(state, vocab)] == ["lung_right", "heart"]


# ---------------------------------------------------------------------------
# the runner: no model call (spec v0.7.3 W-1)
# ---------------------------------------------------------------------------


def _write(vocab: Vocabulary, graph: Graph, state: State) -> tuple[Ran, ScriptedTextLLM]:
    llm = ScriptedTextLLM()
    node = node_of(graph, "generate")
    return run_node(vocab, graph, node, state, make_backends(text_llm=llm)), llm


def test_generate_report_renders_the_plan_without_a_model_call(
    vocab: Vocabulary, graph: Graph
) -> None:
    state = _normal()
    ran, llm = _write(vocab, graph, state)

    report = ran.state.report
    assert ran.ctx.calls == [] and llm.requests == []
    assert report is not None and report.version == 1
    assert report.sentences == plan_report(state, vocab)
    assert report.text == " ".join(s.text for s in plan_report(state, vocab))
    assert report.source is ReportSource.WRITER
    assert ran.state.report_versions == [report]
    assert ran.failures == []


def test_the_forced_template_renders_the_same_report(vocab: Vocabulary, graph: Graph) -> None:
    """The executor's forced template (budget exhaustion, §5.2) is the same rendering; only
    the recorded source differs."""
    state = state_with(
        {**ASSESSED, "heart": RegionStatus.NOT_ASSESSED},
        [
            entry("l", "LUNG_SPOT", A.PRESENT_DEFINITE, "lung_left", Side.LEFT, zone=Zone.UPPER),
            entry("r", "AIR_LEAK", A.INDETERMINATE, "lung_right", Side.RIGHT),
        ],
    )
    rendered, _ = _write(vocab, graph, state)
    forced = TemplateWriter(vocab).write(state)

    assert rendered.state.report is not None and forced.report is not None
    assert rendered.state.report.sentences == forced.report.sentences
    assert (rendered.state.report.source, forced.report.source) == (
        ReportSource.WRITER,
        ReportSource.TEMPLATE,
    )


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
    ran, _ = _write(vocab, graph, state)
    forced = TemplateWriter(vocab).write(state)

    for result in (ran.state, forced):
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
        ran, _ = _write(vocab, graph, state_with(ASSESSED, entries))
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
# an unsided entry with both a right and a left sentence (decision 0010, 2026-11-19)
# ---------------------------------------------------------------------------

BOTH = "an unsided entry cannot join a right and a left sentence yet"


@pytest.mark.integrity
@pytest.mark.xfail(strict=True, reason=BOTH)
def test_an_unsided_entry_less_certain_than_both_sides_is_cited_by_both() -> None:
    right = entry("r", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    left = entry("l", "AIR_LEAK", A.PRESENT_PROBABLE, "lung_left", Side.LEFT)
    unsided = entry("u", "AIR_LEAK", A.INDETERMINATE, "pleura", Side.NA)

    assert _plan(right, left, unsided) == [
        ("There is right air leak.", ["r", "u"]),
        ("Probable left air leak.", ["l", "u"]),
    ]


@pytest.mark.integrity
@pytest.mark.xfail(strict=True, reason=BOTH)
def test_an_unsided_entry_as_certain_as_both_sides_is_cited_by_both() -> None:
    right = entry("r", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    left = entry("l", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_left", Side.LEFT)
    unsided = entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA)

    assert _plan(right, left, unsided) == [
        ("There is right air leak.", ["r", "u"]),
        ("There is left air leak.", ["l", "u"]),
    ]


@pytest.mark.integrity
def test_an_unsided_entry_more_certain_than_one_side_keeps_its_own_sentence() -> None:
    """Joining never raises a sentence's certainty: here it would raise the left one."""
    right = entry("r", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    left = entry("l", "AIR_LEAK", A.INDETERMINATE, "lung_left", Side.LEFT)
    unsided = entry("u", "AIR_LEAK", A.PRESENT_PROBABLE, "pleura", Side.NA)

    assert _plan(right, left, unsided) == [
        ("There is right air leak.", ["r"]),
        ("Possible left air leak.", ["l"]),
        ("Probable air leak.", ["u"]),
    ]


@pytest.mark.xfail(strict=True, reason=BOTH)
def test_an_unsided_entry_cited_by_both_sides_is_not_logged(
    vocab: Vocabulary, graph: Graph
) -> None:
    state = state_with(
        ASSESSED,
        [
            entry("r", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
            entry("l", "AIR_LEAK", A.PRESENT_DEFINITE, "lung_left", Side.LEFT),
            entry("u", "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.NA),
        ],
    )
    ran, _ = _write(vocab, graph, state)

    assert ran.state.conflicts == []


# ---------------------------------------------------------------------------
# the device sentence, once per concept (decision 0010, 2026-11-19)
# ---------------------------------------------------------------------------

DEVICE = "a device sentence is still written once per side"


def _spec_plan(*entries: EvidenceEntry) -> list[tuple[str, list[str]]]:
    """With the real vocabulary: the fixture vocabulary has no device concept."""
    from chestxpg.state import RegionState
    from chestxpg.vocab import load_vocabulary
    from tests.conftest import SPEC_VOCAB_PATH

    spec = load_vocabulary(SPEC_VOCAB_PATH)
    regions = {r: RegionState(status=RegionStatus.ASSESSED) for r in spec.region_ids()}
    state = state_with({}, list(entries)).model_copy(update={"regions": regions})
    return [
        (s.text, s.entry_ids) for s in plan_report(state, spec) if s.kind is SentenceKind.FINDING
    ]


def device(entry_id: str, assertion: Assertion, side: Side) -> EvidenceEntry:
    return entry(entry_id, "SUPPORT_DEVICE", assertion, "devices", side)


@pytest.mark.integrity
@pytest.mark.xfail(strict=True, reason=DEVICE)
def test_devices_on_both_sides_give_one_device_sentence() -> None:
    """The device sentence has no side, so one per side read as a duplicate."""
    entries = [
        device("r", A.PRESENT_DEFINITE, Side.RIGHT),
        device("l", A.PRESENT_DEFINITE, Side.LEFT),
    ]

    assert _spec_plan(*entries) == [("Support device is present.", ["r", "l"])]


@pytest.mark.integrity
@pytest.mark.xfail(strict=True, reason=DEVICE)
def test_an_unsided_device_joins_the_one_device_sentence() -> None:
    entries = [
        device("r", A.PRESENT_DEFINITE, Side.RIGHT),
        device("l", A.PRESENT_DEFINITE, Side.LEFT),
        device("u", A.PRESENT_DEFINITE, Side.NA),
    ]

    assert _spec_plan(*entries) == [("Support device is present.", ["r", "l", "u"])]


@pytest.mark.integrity
def test_one_device_is_one_device_sentence() -> None:
    assert _spec_plan(device("r", A.PRESENT_DEFINITE, Side.RIGHT)) == [
        ("Support device is present.", ["r"])
    ]


@pytest.mark.integrity
def test_a_less_certain_device_keeps_its_sided_sentence() -> None:
    """Only definite devices render the sideless device sentence; a probable one names its
    side, so it is no duplicate."""
    entries = [
        device("r", A.PRESENT_DEFINITE, Side.RIGHT),
        device("l", A.PRESENT_PROBABLE, Side.LEFT),
    ]

    assert _spec_plan(*entries) == [
        ("Support device is present.", ["r"]),
        ("Probable left support device.", ["l"]),
    ]
