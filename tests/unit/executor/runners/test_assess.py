"""ASSESS_REGION runner: request, per-item parsing (§5.2), retry, refusal, empty replies,
recording, the findings-vs-yes/no conflict (spec §3.2, §4.5, §5.2; decisions 0004, 0005,
0007, 0010)."""

from typing import Any

import pytest
import yaml

from chestxpg.backends.scripted import EMPTY, UNPARSABLE, ScriptedVLM
from chestxpg.enums import Assertion, Outcome, RegionStatus, Side, Zone
from chestxpg.executor.runners import QualityFlagUse, RunnerConfig
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import AssessRegionNode, Graph
from chestxpg.state import ConflictStatus
from chestxpg.vocab import Vocabulary
from tests.unit.executor.runners.conftest import (
    VOCAB_PATH,
    Ran,
    finding,
    node_of,
    reply,
    run_node,
    state_with,
    yes_no,
)

A = Assertion
T = "assess_region:lung_right"


def _assess(
    vocab: Vocabulary, graph: Graph, script: list, node_id: str = "assess_lung_right", **kw
) -> Ran:
    node = kw.pop("node", None) or node_of(graph, node_id)
    assert isinstance(node, AssessRegionNode)
    vlm = ScriptedVLM(
        {node.prompt_template: script, node.prompt_template + ":strict": script[1:] or script}
    )
    ran = run_node(
        vocab, graph, node, kw.pop("state", None) or state_with(), make_backends(vlm=vlm)
    )
    ran.vlm = vlm  # type: ignore[attr-defined]
    return ran


def _concepts(ran: Ran) -> list[tuple[str, str]]:
    return [(e.concept, e.assertion.value) for e in ran.state.evidence]


# ---------------------------------------------------------------------------
# request and recording
# ---------------------------------------------------------------------------


def test_valid_read_records_findings_and_yes_no(vocab: Vocabulary, graph: Graph) -> None:
    ran = _assess(
        vocab,
        graph,
        [
            reply(
                [finding("lung_right", "LUNG_SPOT", side="right", zone="upper")],
                [yes_no("lung_right", "AIR_LEAK", "absent")],
            )
        ],
    )

    assert ran.outcome is Outcome.OK
    assert ran.templates == [T]
    spot, leak = ran.state.evidence
    assert (spot.concept, spot.assertion, spot.side, spot.zone) == (
        "LUNG_SPOT",
        A.PRESENT_DEFINITE,
        Side.RIGHT,
        "upper",
    )
    assert (leak.concept, leak.assertion, leak.side) == ("AIR_LEAK", A.ABSENT, Side.RIGHT)
    assert {e.input for e in ran.state.evidence} == {"full_image"}  # graph input copied
    assert {e.source_node for e in ran.state.evidence} == {"assess_lung_right"}
    assert ran.state.regions["lung_right"].status is RegionStatus.ASSESSED
    assert ran.failures == []


def test_request_carries_question_sets_schema_and_quality_flags(
    vocab: Vocabulary, graph: Graph
) -> None:
    state = state_with()
    state.quality.flags = ["pleura"]
    ran = _assess(vocab, graph, [reply(answers=[yes_no("lung_right", "AIR_LEAK")])], state=state)
    (request,) = ran.vlm.requests  # type: ignore[attr-defined]
    merged = vocab.merged_question_set(["lung_right"])

    assert request.template_id == T
    assert request.crop is None
    assert request.image_ref == "img"
    assert request.finding_concepts == merged.finding_concepts
    assert request.yes_no_concepts == merged.yes_no_concepts
    assert request.output_schema_id == "region_findings_v2:lung_right"
    assert request.output_schema == vocab.region_output_schema(["lung_right"])
    assert request.quality_flags == ["pleura"]


def test_side_crop_input_restricts_sides_and_is_copied(vocab: Vocabulary, graph: Graph) -> None:
    node = node_of(graph, "assess_pleura").model_copy(
        update={"input": "crop:left", "prompt_template": "assess_region:pleura:crop_left"}
    )
    ran = _assess(
        vocab,
        graph,
        [
            reply(
                [
                    finding("pleura", "PLEURAL_FLUID", side="right"),  # not the crop's side
                    finding("pleura", "PLEURAL_FLUID", "indeterminate", side="left"),
                ],
                [yes_no("pleura", "AIR_LEAK", "absent")],
            )
        ],
        node=node,
    )
    (request,) = ran.vlm.requests  # type: ignore[attr-defined]

    assert request.crop == "crop:left"
    assert request.output_schema == vocab.region_output_schema(["pleura"], crop_side=Side.LEFT)
    assert [(e.concept, e.side, e.input) for e in ran.state.evidence] == [
        ("PLEURAL_FLUID", Side.LEFT, "crop:left"),
        ("AIR_LEAK", Side.LEFT, "crop:left"),  # yes/no side = the crop's side
    ]
    assert ran.codes == ["parse_fail"]  # the right-side item, dropped as an invalid item


# ---------------------------------------------------------------------------
# §5.2 per item: valid, synonym, OTHER, drop
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["free air", "Free Air", "AIR_LEAK"])
def test_concept_found_by_id_display_or_synonym(vocab: Vocabulary, graph: Graph, text: str) -> None:
    ran = _assess(vocab, graph, [reply([finding("lung_right", text, side="right")])])

    assert _concepts(ran) == [("AIR_LEAK", "present_definite")]
    assert ran.failures == []


def test_synonym_of_a_concept_the_region_does_not_ask_becomes_other(
    vocab: Vocabulary, graph: Graph
) -> None:
    """The heart does not ask AIR_LEAK: "free air" there goes the OTHER path (§5.2)."""
    ran = _assess(vocab, graph, [reply([finding("heart", "free air")])], node_id="assess_heart")

    (other,) = ran.state.evidence
    assert (other.concept, other.other_text) == ("OTHER", "free air")


def test_unknown_concept_becomes_other_when_it_passes_the_checks(
    vocab: Vocabulary, graph: Graph
) -> None:
    ran = _assess(
        vocab,
        graph,
        [
            reply(
                [
                    finding(
                        "lung_right", "small calcified granuloma", "present_probable", side="right"
                    )
                ]
            )
        ],
    )

    (other,) = ran.state.evidence
    assert (other.concept, other.other_text, other.assertion) == (
        "OTHER",
        "small calcified granuloma",
        A.PRESENT_PROBABLE,
    )


@pytest.mark.parametrize(
    "text",
    [
        "one two three four five six seven eight nine",  # > max_tokens (8)
        "a 30% density",  # numeric prior (B8 rule)
        "old scarring",  # a term of a non-active concept (B8 rule)
    ],
)
def test_other_failing_its_checks_is_dropped_as_concept_unmapped(
    vocab: Vocabulary, graph: Graph, text: str
) -> None:
    ran = _assess(vocab, graph, [reply([finding("lung_right", text, side="right")])])

    assert ran.state.evidence == []
    assert ran.codes == ["concept_unmapped"]
    assert ran.outcome is Outcome.OK


# OTHER runtime checks (V7-9, B2.8): a negation cue at the start of the text, or a blockable
# term of an excluded or derived concept, on both routes to OTHER (C.2.6)
BLOCKED = [
    "no lung spot",  # negation cue "no"
    "No pleural thickening",  # cues match whatever the case
    "without free air",  # negation cue "without"
    "negative for spot",  # a cue of two words
    "no finding",  # a cue and a term of the derived concept
    "chest infection",  # a term of the excluded concept
    "right basal infection",  # the term inside the text
    "unremarkable lung",  # a term of the derived concept
]


def _routes(text: str) -> list[dict]:
    """OTHER with `other_text`, and the text given as the concept name (§5.2)."""
    return [
        finding("lung_right", "OTHER", other_text=text, side="right"),
        finding("lung_right", text, "present_probable", side="right"),
    ]


@pytest.mark.parametrize("route", [0, 1], ids=["other-text", "text-as-concept"])
@pytest.mark.parametrize("text", BLOCKED)
def test_negation_led_or_blockable_other_text_is_dropped_as_concept_unmapped(
    vocab: Vocabulary, graph: Graph, text: str, route: int
) -> None:
    ran = _assess(vocab, graph, [reply([_routes(text)[route]])])

    assert ran.state.evidence == []
    assert ran.codes == ["concept_unmapped"]
    assert ran.outcome is Outcome.OK


@pytest.mark.parametrize("route", [0, 1], ids=["other-text", "text-as-concept"])
@pytest.mark.parametrize(
    "text",
    [
        "nodular shadow",  # "no" only as the start of a word
        "small pneumatocele",  # no cue, no blockable term
        "infectious-looking shadow",  # "infection" only as part of another word
        "shadow with no edge",  # a cue that does not start the text
    ],
)
def test_other_text_without_a_cue_or_blockable_term_is_kept(
    vocab: Vocabulary, graph: Graph, text: str, route: int
) -> None:
    ran = _assess(vocab, graph, [reply([_routes(text)[route]])])

    (other,) = ran.state.evidence
    assert (other.concept, other.other_text) == ("OTHER", text)


@pytest.mark.parametrize(
    "item",
    [
        finding("lung_right", "LUNG_SPOT", side="left"),  # side not allowed in lung_right
        finding("lung_right", "LUNG_SPOT", "maybe", side="right"),  # assertion unknown
        finding("lung_right", "LUNG_SPOT", "absent", side="right"),  # absent outside yes/no
        finding("pleura", "PLEURAL_FLUID", side="left"),  # region not covered
        "LUNG_SPOT right upper",  # not an object
    ],
)
def test_invalid_item_is_dropped_and_logged_without_failing_the_region(
    vocab: Vocabulary, graph: Graph, item: object
) -> None:
    ran = _assess(vocab, graph, [reply([item, finding("lung_right", "LUNG_SPOT", side="right")])])

    assert _concepts(ran) == [("LUNG_SPOT", "present_definite")]
    ((code, detail),) = ran.failures
    assert code == "parse_fail" and detail.startswith("item")
    assert ran.outcome is Outcome.OK  # an item problem never makes the region not_assessed
    assert ran.state.regions["lung_right"].status is RegionStatus.ASSESSED


# ---------------------------------------------------------------------------
# lenient attributes (decision 0010 amendment 2026-11-20): severity is not asked and code
# sets n/a (D13); an invalid or missing zone or side becomes n/a where n/a is allowed,
# logged attribute_coerced, instead of dropping the finding
# ---------------------------------------------------------------------------

COERCED = "attribute_coerced"


def test_a_finding_without_severity_is_recorded_with_severity_n_a(
    vocab: Vocabulary, graph: Graph
) -> None:
    ran = _assess(vocab, graph, [reply([finding("lung_right", "LUNG_SPOT", side="right")])])

    (entry,) = ran.state.evidence
    assert entry.severity == "n/a"
    assert ran.failures == []


def test_a_severity_of_n_a_given_anyway_is_ignored(vocab: Vocabulary, graph: Graph) -> None:
    item = finding("lung_right", "LUNG_SPOT", side="right", severity="n/a")
    ran = _assess(vocab, graph, [reply([item])])

    (entry,) = ran.state.evidence
    assert entry.severity == "n/a"
    assert ran.failures == []


def test_another_severity_is_set_to_n_a_and_logged(vocab: Vocabulary, graph: Graph) -> None:
    item = finding("lung_right", "LUNG_SPOT", side="right", severity="mild")
    ran = _assess(vocab, graph, [reply([item])])

    (entry,) = ran.state.evidence
    assert entry.severity == "n/a"
    assert ran.failures == [(COERCED, "item: LUNG_SPOT in lung_right: severity -> n/a")]


@pytest.mark.parametrize("zone", ["posterior", "UPPER", 3, None])
def test_an_invalid_or_missing_zone_becomes_n_a_and_is_logged(
    vocab: Vocabulary, graph: Graph, zone: object
) -> None:
    item = finding("lung_right", "LUNG_SPOT", side="right", zone=zone)
    if zone is None:
        del item["zone"]
    ran = _assess(vocab, graph, [reply([item])])

    (entry,) = ran.state.evidence
    assert (entry.concept, entry.side, entry.zone) == ("LUNG_SPOT", Side.RIGHT, Zone.NA)
    assert ran.failures == [(COERCED, "item: LUNG_SPOT in lung_right: zone -> n/a")]
    assert ran.outcome is Outcome.OK


@pytest.mark.parametrize("side", ["middle", "both sides", None])
def test_an_invalid_or_missing_side_becomes_n_a_where_the_region_allows_it(
    vocab: Vocabulary, graph: Graph, side: object
) -> None:
    item = finding("pleura", "PLEURAL_FLUID", side=side)
    if side is None:
        del item["side"]
    ran = _assess(vocab, graph, [reply([item])], node_id="assess_pleura")

    (entry,) = ran.state.evidence
    assert (entry.concept, entry.side) == ("PLEURAL_FLUID", Side.NA)
    assert ran.failures == [(COERCED, "item: PLEURAL_FLUID in pleura: side -> n/a")]


def test_a_wrong_side_still_drops_the_finding_where_the_region_fixes_the_side(
    vocab: Vocabulary, graph: Graph
) -> None:
    """lung_right allows the right side only, never n/a (vocabulary v0.2 C1)."""
    ran = _assess(vocab, graph, [reply([finding("lung_right", "LUNG_SPOT", side="left")])])

    assert ran.state.evidence == []
    assert ran.codes == ["parse_fail"]


def test_several_coerced_attributes_are_logged_once_per_finding(
    vocab: Vocabulary, graph: Graph
) -> None:
    item = finding("pleura", "PLEURAL_FLUID", side="middle", zone="lower", severity="large")
    ran = _assess(vocab, graph, [reply([item])], node_id="assess_pleura")

    (entry,) = ran.state.evidence
    assert (entry.side, entry.zone, entry.severity) == (Side.NA, Zone.NA, "n/a")
    assert ran.failures == [(COERCED, "item: PLEURAL_FLUID in pleura: side, zone, severity -> n/a")]


def test_a_finding_invalid_otherwise_is_dropped_as_before_and_not_coerced(
    vocab: Vocabulary, graph: Graph
) -> None:
    item = finding("lung_right", "LUNG_SPOT", "maybe", side="right", zone="posterior")
    ran = _assess(vocab, graph, [reply([item])])

    assert ran.state.evidence == []
    ((code, detail),) = ran.failures
    assert code == "parse_fail" and "'maybe'" in detail and "'posterior'" in detail


def test_an_other_finding_with_an_invalid_side_is_kept_unsided(
    vocab: Vocabulary, graph: Graph
) -> None:
    text = "small calcified granuloma"
    item = finding("lung_right", "OTHER", "present_probable", other_text=text, side="left")
    ran = _assess(vocab, graph, [reply([item])])

    (entry,) = ran.state.evidence
    assert (entry.concept, entry.other_text, entry.side) == ("OTHER", text, Side.NA)
    assert ran.failures == [(COERCED, "item: OTHER in lung_right: side -> n/a")]


def test_yes_no_for_an_unknown_concept_is_dropped(vocab: Vocabulary, graph: Graph) -> None:
    ran = _assess(vocab, graph, [reply(answers=[yes_no("lung_right", "HIDDEN_MASS")])])

    assert ran.state.evidence == []
    assert ran.codes == ["concept_unmapped"]


# ---------------------------------------------------------------------------
# unparsable, refused, empty (§5.2, decision 0007 Q3)
# ---------------------------------------------------------------------------


def test_unparsable_then_valid_uses_the_strict_retry(vocab: Vocabulary, graph: Graph) -> None:
    ran = _assess(
        vocab, graph, [UNPARSABLE, reply([finding("lung_right", "LUNG_SPOT", side="right")])]
    )

    assert ran.templates == [T, T + ":strict"]  # the retry counts as a call
    assert ran.outcome is Outcome.OK
    assert [c.status for c in ran.ctx.calls] == [Outcome.PARSE_FAIL, Outcome.OK]


@pytest.mark.parametrize(
    ("script", "outcome"),
    [
        ([UNPARSABLE, UNPARSABLE], Outcome.PARSE_FAIL),
        ([EMPTY, EMPTY], Outcome.REFUSED),
        ([{"findings": "none"}, {"answer": 3}], Outcome.PARSE_FAIL),
    ],
)
def test_failed_read_after_the_retry(
    vocab: Vocabulary, graph: Graph, script: list, outcome: Outcome
) -> None:
    ran = _assess(vocab, graph, script)

    assert ran.outcome is outcome
    assert len(ran.ctx.calls) == 2
    assert ran.state.evidence == []


def test_no_retry_when_max_calls_is_one(vocab: Vocabulary, graph: Graph) -> None:
    node = node_of(graph, "assess_lung_right").model_copy(update={"max_calls": 1})
    ran = _assess(vocab, graph, [UNPARSABLE], node=node)

    assert ran.outcome is Outcome.PARSE_FAIL
    assert len(ran.ctx.calls) == 1


@pytest.mark.integrity
def test_empty_reply_from_a_region_with_yes_no_questions_is_refused(
    vocab: Vocabulary, graph: Graph
) -> None:
    """Decision 0007 Q3: the VLM skipped questions it was asked."""
    ran = _assess(vocab, graph, [reply(), reply()])

    assert ran.outcome is Outcome.REFUSED
    assert len(ran.ctx.calls) == 2


def test_empty_reply_from_a_region_without_yes_no_questions_is_nothing_found(
    graph: Graph,
) -> None:
    from chestxpg.vocab import Vocabulary as V

    data = yaml.safe_load(VOCAB_PATH.read_text(encoding="utf-8"))
    (heart,) = [c for c in data["concepts"] if c["id"] == "BIG_HEART"]
    heart["pertinent_negative"] = {"value": False}
    no_yes_no = V(data)
    ran = _assess(no_yes_no, graph, [reply()], node_id="assess_heart")

    assert ran.outcome is Outcome.OK
    assert len(ran.ctx.calls) == 1
    assert ran.state.regions["heart"].status is RegionStatus.ASSESSED


# ---------------------------------------------------------------------------
# a finding and a yes/no answer that disagree (decision 0004 note)
# ---------------------------------------------------------------------------


def test_present_finding_and_absent_answer_are_one_conflict(
    vocab: Vocabulary, graph: Graph
) -> None:
    ran = _assess(
        vocab,
        graph,
        [
            reply(
                [finding("lung_right", "AIR_LEAK", side="right")],
                [yes_no("lung_right", "AIR_LEAK", "absent")],
            )
        ],
    )

    present, absent = ran.state.evidence
    (conflict,) = ran.state.conflicts
    assert (present.assertion, absent.assertion) == (A.PRESENT_DEFINITE, A.ABSENT)
    assert conflict.type == "finding_vs_yes_no"
    assert conflict.entry_ids == [present.entry_id, absent.entry_id]
    assert conflict.status is ConflictStatus.OPEN


def test_agreeing_finding_and_answer_are_no_conflict(vocab: Vocabulary, graph: Graph) -> None:
    ran = _assess(
        vocab,
        graph,
        [
            reply(
                [finding("lung_right", "AIR_LEAK", side="right")],
                [yes_no("lung_right", "AIR_LEAK", "present_definite")],
            )
        ],
    )

    assert ran.state.conflicts == []


# ---------------------------------------------------------------------------
# QUALITY_CHECK (decision 0010 answer 5; reply field and values: decision 0017, item 2;
# a reason per affected region: decision 0010 amendment 2026-11-20)
# ---------------------------------------------------------------------------

REASONS = ["cut_off", "overlying_object", "rotation", "exposure", "motion"]


def _quality(
    vocab: Vocabulary, graph: Graph, reply: object, config: RunnerConfig | None = None
) -> Ran:
    vlm = ScriptedVLM({"quality_v1": [reply]})
    node = node_of(graph, "quality")
    return run_node(vocab, graph, node, state_with(), make_backends(vlm=vlm), config=config)


# advisory quality flags (decision 0010 amendment 2026-11-20, "Quality flags advisory")
ADVISORY = RunnerConfig(quality_flags=QualityFlagUse.ADVISORY)


def test_the_quality_flags_hedge_by_default_as_the_spec_has_them() -> None:
    assert [mode.value for mode in QualityFlagUse] == ["hedge", "advisory"]
    assert RunnerConfig().quality_flags is QualityFlagUse.HEDGE


def test_advisory_flags_are_logged_but_not_stored(vocab: Vocabulary, graph: Graph) -> None:
    reply = {
        "projection": "PA",
        "affected_regions": [
            {"region": "pleura", "reason": "cut_off"},
            {"region": "heart", "reason": "motion"},
            {"region": "pleura", "reason": "exposure"},  # a second reason: logged once
        ],
    }
    ran = _quality(vocab, graph, reply, ADVISORY)

    assert ran.outcome is Outcome.OK
    assert ran.state.quality.flags == []  # so no quality note, no hedge, negatives allowed
    assert ran.state.quality.projection == "PA"  # the fields are stored as before
    assert ran.failures == [
        ("quality_flag_not_applied", "pleura: cut_off"),
        ("quality_flag_not_applied", "heart: motion"),
    ]


def test_advisory_mode_still_logs_a_flag_without_a_reason(vocab: Vocabulary, graph: Graph) -> None:
    reply = {"affected_regions": ["lung_left", {"region": "heart", "reason": "rotation"}]}
    ran = _quality(vocab, graph, reply, ADVISORY)

    assert ran.state.quality.flags == []
    assert ran.failures == [
        ("quality_flag_without_reason", "lung_left"),
        ("quality_flag_not_applied", "heart: rotation"),
    ]


def test_hedge_mode_stores_the_flags_and_logs_none_as_not_applied(
    vocab: Vocabulary, graph: Graph
) -> None:
    reply = {"affected_regions": [{"region": "heart", "reason": "rotation"}]}
    ran = _quality(vocab, graph, reply, RunnerConfig(quality_flags=QualityFlagUse.HEDGE))

    assert ran.state.quality.flags == ["heart"]
    assert ran.failures == []


def test_quality_check_stores_fields_and_affected_regions(vocab: Vocabulary, graph: Graph) -> None:
    ran = _quality(
        vocab,
        graph,
        {
            "projection": "AP",
            "rotation": "mild",
            "affected_regions": [
                {"region": "pleura", "reason": "cut_off"},
                {"region": "not_a_region", "reason": "motion"},
            ],
        },
    )

    assert ran.outcome is Outcome.OK
    assert (ran.state.quality.projection, ran.state.quality.rotation) == ("AP", "mild")
    assert ran.state.quality.flags == ["pleura"]  # only coverage regions, stored as flags
    assert ran.templates == ["quality_v1"]
    assert ran.failures == []  # a region outside the coverage is dropped, as before


@pytest.mark.parametrize("reason", REASONS)
def test_each_reason_on_the_list_flags_its_region(
    vocab: Vocabulary, graph: Graph, reason: str
) -> None:
    ran = _quality(vocab, graph, {"affected_regions": [{"region": "heart", "reason": reason}]})

    assert ran.state.quality.flags == ["heart"]
    assert ran.failures == []


@pytest.mark.parametrize(
    "flag",
    [
        "pleura",  # a region ID alone: the reply format before reasons
        {"region": "pleura"},
        {"region": "pleura", "reason": "poor quality"},
        {"region": "pleura", "reason": None},
        {"region": "pleura", "reason": ["cut_off"]},
    ],
)
def test_a_region_flag_without_a_valid_reason_is_ignored_and_logged(
    vocab: Vocabulary, graph: Graph, flag: object
) -> None:
    ran = _quality(vocab, graph, {"projection": "PA", "affected_regions": [flag]})

    assert ran.outcome is Outcome.OK
    assert ran.state.quality.flags == []
    assert ran.state.quality.projection == "PA"  # the fields are still stored
    assert ran.failures == [("quality_flag_without_reason", "pleura")]


def test_flags_with_and_without_a_reason_are_told_apart(vocab: Vocabulary, graph: Graph) -> None:
    ran = _quality(
        vocab,
        graph,
        {
            "affected_regions": [
                {"region": "lung_right", "reason": "rotation"},
                {"region": "heart", "reason": "unclear"},
                "lung_left",
                {"region": "pleura", "reason": "exposure"},
                {"region": "lung_right", "reason": "motion"},  # a second reason: flagged once
            ]
        },
    )

    assert ran.state.quality.flags == ["lung_right", "pleura"]
    assert ran.failures == [
        ("quality_flag_without_reason", "heart"),
        ("quality_flag_without_reason", "lung_left"),
    ]


@pytest.mark.parametrize("flag", ["not_a_region", {"region": "not_a_region"}, {"reason": "motion"}])
def test_a_flag_outside_the_coverage_is_dropped_without_a_log(
    vocab: Vocabulary, graph: Graph, flag: object
) -> None:
    ran = _quality(vocab, graph, {"affected_regions": [flag]})

    assert ran.state.quality.flags == []
    assert ran.failures == []


def test_the_old_flags_field_is_not_read(vocab: Vocabulary, graph: Graph) -> None:
    ran = _quality(vocab, graph, {"projection": "PA", "flags": ["pleura"]})

    assert ran.state.quality.flags == []


def test_the_quality_schema_lists_the_values_the_regions_and_the_reasons(
    vocab: Vocabulary, graph: Graph
) -> None:
    vlm = ScriptedVLM({"quality_v1": [{"affected_regions": []}]})
    run_node(vocab, graph, node_of(graph, "quality"), state_with(), make_backends(vlm=vlm))

    (request,) = vlm.requests
    properties = request.output_schema["properties"]
    assert properties["projection"]["enum"] == ["PA", "AP", "unknown"]
    assert properties["rotation"]["enum"] == ["none", "mild", "marked", "unknown"]
    assert properties["inspiration"]["enum"] == ["adequate", "low", "unknown"]
    assert properties["penetration"]["enum"] == ["adequate", "under", "over", "unknown"]
    assert set(request.output_schema["required"]) == set(properties)
    flag = properties["affected_regions"]["items"]
    assert flag["type"] == "object"
    assert flag["additionalProperties"] is False
    assert flag["required"] == ["region", "reason"]
    assert flag["properties"]["region"]["enum"] == vocab.region_ids()
    assert flag["properties"]["reason"]["enum"] == REASONS


def test_a_quality_value_off_the_list_is_still_stored_as_a_string(
    vocab: Vocabulary, graph: Graph
) -> None:
    """The values are a draft (T1); a reply is stored as given, as before."""
    vlm = ScriptedVLM({"quality_v1": [{"projection": "lateral", "affected_regions": []}]})
    ran = run_node(vocab, graph, node_of(graph, "quality"), state_with(), make_backends(vlm=vlm))

    assert ran.state.quality.projection == "lateral"


def test_unparsable_quality_check_changes_nothing(vocab: Vocabulary, graph: Graph) -> None:
    vlm = ScriptedVLM({"quality_v1": [UNPARSABLE]})
    state = state_with()
    ran = run_node(vocab, graph, node_of(graph, "quality"), state, make_backends(vlm=vlm))

    assert ran.outcome is Outcome.PARSE_FAIL
    assert ran.state.quality == state.quality


# ---------------------------------------------------------------------------
# a reply without a yes/no list (decision 0017 amendment 2026-11-12)
# ---------------------------------------------------------------------------


def _reply_of(parsed: object) -> object:
    from chestxpg.backends.scripted import meta
    from chestxpg.backends.types import VLMResponse

    return VLMResponse(raw_output="{}", parsed=parsed, meta=meta())  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "parsed",
    [{"findings": []}, {"findings": [{"concept": "X"}]}, {"findings": [], "yes_no": []}],
)
def test_a_read_that_asks_no_question_may_leave_out_the_yes_no_list(parsed: dict) -> None:
    """The first smoke test: every such reply left the list out, as the prompt no longer
    shows Part 2."""
    from chestxpg.executor.runners._assess import _classify

    assert _classify(_reply_of(parsed), asks_yes_no=False) is Outcome.OK  # type: ignore[arg-type]


@pytest.mark.parametrize("parsed", [{"findings": []}, {"findings": [{"concept": "X"}]}])
def test_a_read_that_asks_questions_still_needs_the_yes_no_list(parsed: dict) -> None:
    from chestxpg.executor.runners._assess import _classify

    assert _classify(_reply_of(parsed), asks_yes_no=True) is Outcome.PARSE_FAIL  # type: ignore[arg-type]


def test_a_yes_no_value_that_is_not_a_list_is_still_unparsable() -> None:
    from chestxpg.executor.runners._assess import _classify

    reply = _reply_of({"findings": [], "yes_no": None})
    assert _classify(reply, asks_yes_no=False) is Outcome.PARSE_FAIL  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# the checklist reply value not_seen (researcher decision 2026-11-23, task 3d O1): a findings
# item answered not_seen is "not seen in this region"; it creates no entry, never absent (R1),
# and is no failure
# ---------------------------------------------------------------------------


def test_a_not_seen_finding_creates_no_entry_and_no_failure(
    vocab: Vocabulary, graph: Graph
) -> None:
    ran = _assess(
        vocab,
        graph,
        [
            reply(
                [finding("lung_right", "LUNG_SPOT", assertion="not_seen")],
                [yes_no("lung_right", "AIR_LEAK", "absent")],
            )
        ],
    )

    assert _concepts(ran) == [("AIR_LEAK", "absent")]
    assert ran.failures == []
    assert ran.outcome is Outcome.OK
    assert ran.state.regions["lung_right"].status is RegionStatus.ASSESSED


@pytest.mark.integrity
def test_not_seen_never_becomes_absent(vocab: Vocabulary, graph: Graph) -> None:
    """R1: absent comes only from yes/no answers; not_seen is not one."""
    ran = _assess(vocab, graph, [reply([finding("lung_right", "LUNG_SPOT", assertion="not_seen")])])

    assert all(e.assertion is not A.ABSENT for e in ran.state.evidence)
    assert [e for e in ran.state.evidence if e.concept == "LUNG_SPOT"] == []


@pytest.mark.integrity
def test_a_not_seen_yes_no_answer_is_still_invalid(vocab: Vocabulary, graph: Graph) -> None:
    """A yes/no question needs one of its own answers; not_seen is a findings value only."""
    ran = _assess(
        vocab,
        graph,
        [
            reply(
                [finding("lung_right", "LUNG_SPOT", assertion="not_seen")],
                [yes_no("lung_right", "AIR_LEAK", "not_seen")],
            )
        ],
    )

    assert _concepts(ran) == []
    ((code, detail),) = ran.failures
    assert code == "parse_fail" and detail.startswith("item")


def test_the_parser_lists_the_not_seen_concepts(vocab: Vocabulary) -> None:
    from chestxpg.executor.runners._items import ItemParser

    schema = vocab.region_output_schema(["lung_right"])
    parser = ItemParser(vocab, {"lung_right": vocab.question_set("lung_right")}, schema, None)
    result = parser.parse(
        reply(
            [
                finding("lung_right", "LUNG_SPOT", assertion="not_seen"),
                finding("lung_right", "UNKNOWN_THING", assertion="not_seen"),
            ]
        )
    )

    assert result.answers == [] and result.drops == [] and result.issues == []
    assert result.not_seen == [("lung_right", "LUNG_SPOT")]  # an unknown concept is ignored


# ---------------------------------------------------------------------------
# a yes/no question answered absent in the findings list (task 3d round 2, item 4): it was asked
# in Part 2 of the same prompt, so it becomes that question's answer, logged attribute_coerced,
# when Part 2 does not answer it; otherwise it is dropped as before
# ---------------------------------------------------------------------------

MOVED = "item: AIR_LEAK in lung_right: findings answer absent -> yes/no answer"


@pytest.mark.integrity
def test_an_unanswered_question_answered_absent_in_the_findings_becomes_its_answer(
    vocab: Vocabulary, graph: Graph
) -> None:
    item = finding("lung_right", "AIR_LEAK", assertion="absent")
    ran = _assess(vocab, graph, [reply([item], [])])

    assert _concepts(ran) == [("AIR_LEAK", "absent")]
    assert ran.failures == [(COERCED, MOVED)]
    (entry,) = ran.state.evidence
    assert entry.side == Side.RIGHT  # the yes/no answer's side, as Part 2 gives it


@pytest.mark.integrity
def test_a_question_answered_in_part_2_keeps_that_answer(vocab: Vocabulary, graph: Graph) -> None:
    item = finding("lung_right", "AIR_LEAK", assertion="absent")
    ran = _assess(
        vocab, graph, [reply([item], [yes_no("lung_right", "AIR_LEAK", "present_probable")])]
    )

    assert _concepts(ran) == [("AIR_LEAK", "present_probable")]
    assert all(code != COERCED for code, _ in ran.failures)


@pytest.mark.integrity
def test_absent_in_the_findings_for_a_concept_not_asked_as_a_question_is_still_dropped(
    vocab: Vocabulary, graph: Graph
) -> None:
    """R1: absent comes only from a question the read asked."""
    ran = _assess(vocab, graph, [reply([finding("lung_right", "LUNG_SPOT", assertion="absent")])])

    assert all(e.assertion is not A.ABSENT for e in ran.state.evidence)
    assert all(code != COERCED for code, _ in ran.failures)


# ---------------------------------------------------------------------------
# at most one OTHER item per region per read (task 3d round 2): the first valid one is kept,
# later ones are dropped and logged (the prompt and schema already ask for at most one)
# ---------------------------------------------------------------------------


def _other(region: str, text: str) -> dict[str, Any]:
    return {"region": region, "concept": "OTHER", "other_text": text, "assertion": "indeterminate"}


def test_only_the_first_other_item_of_a_region_is_kept(vocab: Vocabulary, graph: Graph) -> None:
    items = [_other("lung_right", "rounded band"), _other("lung_right", "linear band")]
    ran = _assess(vocab, graph, [reply(items)])

    others = [e for e in ran.state.evidence if e.concept == "OTHER"]
    assert [e.other_text for e in others] == ["rounded band"]
    ((code, detail),) = ran.failures
    assert code == "parse_fail" and detail == "item: OTHER in lung_right: a second OTHER item"
    assert ran.outcome is Outcome.OK


def test_a_dropped_other_item_does_not_use_up_the_region_s_one(
    vocab: Vocabulary, graph: Graph
) -> None:
    """An OTHER item that fails its checks is not kept, so the next valid one is."""
    items = [_other("lung_right", "no finding"), _other("lung_right", "linear band")]
    ran = _assess(vocab, graph, [reply(items)])

    assert [e.other_text for e in ran.state.evidence if e.concept == "OTHER"] == ["linear band"]


# ---------------------------------------------------------------------------
# an OTHER item that names no finding (task 3d round 2): its text is only a placeholder word of
# the run's list, or only words of its region's own scope and display name; dropped, logged
# ---------------------------------------------------------------------------

NO_FINDING = "item: OTHER in lung_right: names no finding"


def _assess_with(vocab: Vocabulary, graph: Graph, items: list, placeholders: set[str]) -> Ran:
    node = node_of(graph, "assess_lung_right")
    assert isinstance(node, AssessRegionNode)
    vlm = ScriptedVLM({node.prompt_template: [reply(items)]})
    config = RunnerConfig(other_placeholders=frozenset(placeholders))
    return run_node(vocab, graph, node, state_with(), make_backends(vlm=vlm), config=config)


@pytest.mark.parametrize("text", ["right lung", "Lung.", "the right lungs"])
def test_an_other_item_naming_only_its_region_is_dropped(
    vocab: Vocabulary, graph: Graph, text: str
) -> None:
    ran = _assess_with(vocab, graph, [_other("lung_right", text)], set())

    assert not [e for e in ran.state.evidence if e.concept == "OTHER"]
    assert ran.failures == [("parse_fail", NO_FINDING)]
    assert ran.outcome is Outcome.OK


@pytest.mark.parametrize("text", ["none", "N/A", "None."])
def test_an_other_item_that_is_a_placeholder_word_is_dropped(
    vocab: Vocabulary, graph: Graph, text: str
) -> None:
    ran = _assess_with(vocab, graph, [_other("lung_right", text)], {"none", "n/a"})

    assert not [e for e in ran.state.evidence if e.concept == "OTHER"]
    assert ran.failures == [("parse_fail", NO_FINDING)]


def test_without_a_placeholder_list_a_placeholder_word_is_kept(
    vocab: Vocabulary, graph: Graph
) -> None:
    ran = _assess_with(vocab, graph, [_other("lung_right", "none")], set())

    assert [e.other_text for e in ran.state.evidence if e.concept == "OTHER"] == ["none"]


@pytest.mark.parametrize("text", ["right lung band", "rounded band", "band"])
def test_an_other_item_naming_something_besides_its_region_is_kept(
    vocab: Vocabulary, graph: Graph, text: str
) -> None:
    ran = _assess_with(vocab, graph, [_other("lung_right", text)], {"none"})

    assert [e.other_text for e in ran.state.evidence if e.concept == "OTHER"] == [text]
    assert ran.failures == []


def test_an_other_item_naming_no_finding_does_not_use_up_the_region_s_one(
    vocab: Vocabulary, graph: Graph
) -> None:
    items = [_other("lung_right", "right lung"), _other("lung_right", "linear band")]
    ran = _assess_with(vocab, graph, items, set())

    assert [e.other_text for e in ran.state.evidence if e.concept == "OTHER"] == ["linear band"]
    assert ran.failures == [("parse_fail", NO_FINDING)]
