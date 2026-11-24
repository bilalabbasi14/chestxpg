"""The fields a template may use (spec v0.7 §3.2, §4.2, §5.1; decision 0017). Study content
comes from the request only; fixed vocabulary text (display names, scope, each concept's
sides and zones) is looked up by the IDs the request carries; line formats and optional
blocks are fragments of the template set. A field the request cannot give is an error when
a template uses it."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from chestxpg.backends.types import (
    ControllerContext,
    DecodingParams,
    EntrySummary,
    GuidanceContext,
    StateSummary,
    TextLLMRequest,
    TextLLMRole,
    VLMFreeTextRequest,
    VLMRequest,
)
from chestxpg.enums import Assertion, Outcome, RegionStatus, Side
from chestxpg.models import TemplateError, TemplateSet, load_template_set
from chestxpg.models.fields import (
    EntryAliases,
    controller_fields,
    free_text_fields,
    guidance_fields,
    text_fields,
    vlm_fields,
)
from chestxpg.models.parsing import controller_schema
from chestxpg.state import PathStep, Support, SupportSource
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR
from tests.fakes.engines import template_set_file
from tests.unit.executor.runners.conftest import entry

ZERO = DecodingParams(temperature=0)
A = Assertion
STUDY_HASH = "ab" * 32  # entry IDs begin with the hashed study ID, as in a real run


def eid(n: int) -> str:
    return f"{STUDY_HASH}:a1:c{n}:0"


@pytest.fixture(scope="module")
def vocab() -> Vocabulary:
    return load_vocabulary(FIXTURES_DIR / "vocab" / "validator.yaml")


@pytest.fixture(scope="module")
def templates(tmp_path_factory: pytest.TempPathFactory) -> TemplateSet:
    return load_template_set(template_set_file(tmp_path_factory.mktemp("t") / "t.yaml"))


def region_request(vocab: Vocabulary, covers: list[str], **changes: Any) -> VLMRequest:
    """The request AssessRunner builds for `covers` (full image unless `crop` is given)."""
    crop = changes.get("crop")
    merged = vocab.merged_question_set(covers)
    side = {"crop:right": Side.RIGHT, "crop:left": Side.LEFT}.get(crop or "")
    fields: dict[str, Any] = {
        "call_id": "c1",
        "template_id": "assess_region:" + "+".join(covers),
        "image_ref": "f" * 64,
        "finding_concepts": merged.finding_concepts,
        "yes_no_concepts": merged.yes_no_concepts,
        "output_schema_id": "region_findings_v2:" + "+".join(covers),
        "output_schema": vocab.region_output_schema(covers, crop_side=side),
        "decoding": ZERO,
    }
    return VLMRequest(**(fields | changes))


def targeted_request(concept: str, **changes: Any) -> VLMRequest:
    fields: dict[str, Any] = {
        "call_id": "c2",
        "template_id": f"zoom:{concept}",
        "image_ref": "f" * 64,
        "finding_concepts": [concept],
        "output_schema_id": "targeted_answer_v2",
        "output_schema": {"type": "object"},
        "decoding": ZERO,
    }
    return VLMRequest(**(fields | changes))


# ---------------------------------------------------------------------------
# region reads
# ---------------------------------------------------------------------------


def test_a_single_region_read_names_its_region_concepts_and_questions(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    fields = vlm_fields(region_request(vocab, ["lung_right"]), vocab, templates)

    assert fields["region_id"] == "lung_right"
    assert fields["region_display"] == fields["region_displays"] == "right lung"
    assert fields["region_scope"] == ""  # the fixture vocabulary lists no scope
    # each concept with its own sides and zones; OTHER, which the template explains apart,
    # with its sides only (decision 0017 amendment 2026-11-13)
    assert fields["finding_concepts"] == (
        'LUNG_SPOT=lung spot <"right"|"upper", "middle", "lower", "n/a">\n'
        'AIR_LEAK=air leak <"right"|"upper", "lower", "n/a">\n'
        'OTHER <"right", "n/a">'
    )
    assert fields["yes_no_questions"] == "AIR_LEAK?"
    assert fields["other_max_tokens"] == "8"
    assert json.loads(fields["output_schema"]) == vocab.region_output_schema(["lung_right"])


def test_each_concept_lists_its_own_sides_and_zones(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    """Exactly the values of the concept's schema branch (decision 0017 amendment
    2026-11-13). A region's combined listing offered values some of its concepts do not
    take, and the schema dropped the items that used them."""
    pleura = vlm_fields(region_request(vocab, ["pleura"]), vocab, templates)
    heart = vlm_fields(region_request(vocab, ["heart"]), vocab, templates)

    assert pleura["finding_concepts"] == (
        'PLEURAL_FLUID=pleural fluid <"right", "left", "bilateral", "n/a"|"n/a">\n'
        'AIR_LEAK=air leak <"right", "left", "bilateral", "n/a"|"upper", "lower", "n/a">\n'
        'OTHER <"right", "left", "bilateral", "n/a">'
    )
    assert heart["finding_concepts"] == 'BIG_HEART=big heart <"n/a"|"n/a">\nOTHER <"n/a">'


def test_no_combined_side_or_zone_listing_is_given(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    fields = vlm_fields(region_request(vocab, ["pleura"]), vocab, templates)

    assert "allowed_sides" not in fields and "allowed_zones" not in fields


def test_a_merged_read_lists_concepts_and_questions_per_region(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    fields = vlm_fields(region_request(vocab, ["lung_right", "lung_left"]), vocab, templates)

    assert fields["region_displays"] == "right lung, left lung"
    # each region's concepts with that region's sides (decision 0017 amendment 2026-11-13)
    assert fields["finding_concepts"] == (
        "[lung_right|right lung]\n"
        'LUNG_SPOT=lung spot <"right"|"upper", "middle", "lower", "n/a">\n'
        'AIR_LEAK=air leak <"right"|"upper", "lower", "n/a">\n'
        'OTHER <"right", "n/a">\n\n'
        "[lung_left|left lung]\n"
        'LUNG_SPOT=lung spot <"left"|"upper", "middle", "lower", "n/a">\n'
        'AIR_LEAK=air leak <"left"|"upper", "lower", "n/a">\n'
        'OTHER <"left", "n/a">'
    )
    # a question asked in two regions is asked once per region (§3.2)
    assert (
        fields["yes_no_questions"]
        == "[lung_right|right lung]\nAIR_LEAK?\n\n[lung_left|left lung]\nAIR_LEAK?"
    )
    with pytest.raises(TemplateError, match="region_display"):
        fields["region_display"]
    with pytest.raises(TemplateError, match="region_id"):
        fields["region_id"]


def test_a_crop_names_its_side_and_restricts_the_sides(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    request = region_request(vocab, ["pleura"], crop="crop:left")

    fields = vlm_fields(request, vocab, templates)

    assert fields["crop_side"] == "left"
    # each concept on the crop's side; OTHER also without a side
    assert fields["finding_concepts"] == (
        'PLEURAL_FLUID=pleural fluid <"left"|"n/a">\n'
        'AIR_LEAK=air leak <"left"|"upper", "lower", "n/a">\n'
        'OTHER <"left", "n/a">'
    )
    with pytest.raises(TemplateError, match="crop_side"):
        vlm_fields(region_request(vocab, ["pleura"]), vocab, templates)["crop_side"]


def test_the_lists_hold_only_the_concepts_the_request_asks(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    """The vocabulary gives text only: what is asked comes from the request (§4.2)."""
    request = region_request(
        vocab, ["lung_right"], finding_concepts=["LUNG_SPOT", "OTHER"], yes_no_concepts=[]
    )

    fields = vlm_fields(request, vocab, templates)
    without_other = vlm_fields(
        request.model_copy(update={"finding_concepts": ["LUNG_SPOT"]}), vocab, templates
    )

    spot = 'LUNG_SPOT=lung spot <"right"|"upper", "middle", "lower", "n/a">'
    assert fields["finding_concepts"] == spot + '\nOTHER <"right", "n/a">'
    assert without_other["finding_concepts"] == spot  # no OTHER line unless asked
    assert fields["yes_no_questions"] == ""


def test_the_questions_block_appears_only_when_there_are_questions(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    """Decision 0017 amendment 2026-11-10: a read asking no yes/no question has no Part 2;
    its schema still requires an empty yes/no list."""
    single = vlm_fields(region_request(vocab, ["lung_right"]), vocab, templates)
    merged = vlm_fields(region_request(vocab, ["lung_right", "lung_left"]), vocab, templates)
    none = region_request(vocab, ["lung_right"], yes_no_concepts=[])

    assert single["yes_no_part"] == "Q2 lung_right: AIR_LEAK?"
    assert merged["yes_no_part"] == (
        "Q2M: [lung_right|right lung]\nAIR_LEAK?\n\n[lung_left|left lung]\nAIR_LEAK?"
    )
    assert vlm_fields(none, vocab, templates)["yes_no_part"] == ""


def test_the_quality_note_appears_only_for_a_flagged_covered_region(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    def note(flags: list[str]) -> str:
        request = region_request(vocab, ["lung_right", "lung_left"], quality_flags=flags)
        return vlm_fields(request, vocab, templates)["quality_note"]

    assert note([]) == ""
    assert note(["heart"]) == ""  # not a covered region
    assert note(["heart", "lung_left", "lung_right"]) == "NOTE right lung, left lung"


# ---------------------------------------------------------------------------
# targeted reads and the quality check
# ---------------------------------------------------------------------------


def test_a_zoom_names_its_concept_and_crop_side(vocab: Vocabulary, templates: TemplateSet) -> None:
    fields = vlm_fields(targeted_request("AIR_LEAK", crop="crop:right"), vocab, templates)

    assert (fields["concept_id"], fields["concept_display"], fields["crop_side"]) == (
        "AIR_LEAK",
        "air leak",
        "right",
    )
    with pytest.raises(TemplateError, match="region_display"):
        fields["region_display"]


def test_a_probe_lists_the_sides_its_concept_may_take(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    fields = vlm_fields(
        targeted_request("AIR_LEAK", template_id="probe:AIR_LEAK"), vocab, templates
    )

    # every side the regions asking AIR_LEAK allow it
    assert fields["concept_sides"] == '"right", "left", "bilateral", "n/a"'


def test_a_targeted_field_needs_exactly_one_concept(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    fields = vlm_fields(region_request(vocab, ["lung_right"]), vocab, templates)

    with pytest.raises(TemplateError, match="concept_id"):
        fields["concept_id"]


def test_the_quality_check_lists_every_region(vocab: Vocabulary, templates: TemplateSet) -> None:
    request = VLMRequest(
        call_id="q",
        template_id="quality_v1",
        image_ref="f" * 64,
        output_schema_id="quality_v1",
        output_schema={"type": "object"},
        decoding=ZERO,
    )

    assert vlm_fields(request, vocab, templates)["region_list"] == (
        "lung_right=right lung\nlung_left=left lung\npleura=pleura\nheart=heart"
    )


def test_the_vlm_fields_are_these(vocab: Vocabulary, templates: TemplateSet) -> None:
    """Call and image IDs, decoding and raw quality flags are not content (§4.2)."""
    assert set(vlm_fields(region_request(vocab, ["heart"]), vocab, templates)) == {
        "region_id",
        "region_display",
        "region_displays",
        "region_scope",
        "quality_note",
        "finding_concepts",
        "yes_no_questions",
        "yes_no_part",
        "findings_part",
        "other_max_tokens",
        "crop_side",
        "finding",  # arm B's zoom only (decision 0021)
        "concept_id",
        "concept_display",
        "concept_sides",
        "region_list",
        "output_schema",
    }


def test_the_single_pass_sees_the_image_and_the_template_only() -> None:
    request = VLMFreeTextRequest(
        call_id="a", template_id="arm_a_findings_v1", image_ref="f", decoding=ZERO
    )

    assert dict(free_text_fields(request)) == {}


# ---------------------------------------------------------------------------
# the text roles
# ---------------------------------------------------------------------------


def _verifier_request() -> TextLLMRequest:
    return TextLLMRequest(
        call_id="v",
        role=TextLLMRole.VERIFIER,
        template_id="verifier:V1",
        evidence=[
            entry(eid(2), "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.RIGHT),
            entry(eid(1), "AIR_LEAK", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT),
            entry(eid(3), "BIG_HEART", A.ABSENT, "heart", Side.NA),
        ],
        output_schema={"type": "object"},
        decoding=ZERO,
    )


def test_the_verifier_sees_one_line_per_entry(vocab: Vocabulary, templates: TemplateSet) -> None:
    support = Support(source=SupportSource.VLM_CROP, agrees=False, call_id="z1")
    entries = [
        entry(eid(5), "AIR_LEAK", A.PRESENT_DEFINITE, "pleura", Side.RIGHT, support=[support]),
        entry(
            eid(4), "OTHER", A.PRESENT_PROBABLE, "heart", Side.NA, other_text="small calcified spot"
        ),
    ]
    request = TextLLMRequest(
        call_id="v",
        role=TextLLMRole.VERIFIER,
        template_id="verifier:V1",
        evidence=entries,
        decoding=ZERO,
    )

    aliases = EntryAliases()
    lines = text_fields(request, vocab, templates, aliases)["evidence_table"].splitlines()

    assert [json.loads(line) for line in lines] == [
        {
            "entry_id": "e1",
            "concept": "AIR_LEAK",
            "display": "air leak",
            "assertion": "present_definite",
            "side": "right",
            "region": "pleura",
            "support": [{"source": "vlm_crop", "agrees": False}],
        },
        {
            "entry_id": "e2",
            "concept": "OTHER",
            "display": "small calcified spot",  # OTHER is shown by its text
            "assertion": "present_probable",
            "side": "n/a",
            "region": "heart",
            "support": [],
        },
    ]
    assert aliases.mapping == {"e1": eid(5), "e2": eid(4)}  # in the order the rows show them


# ---------------------------------------------------------------------------
# entry-ID aliases (decision 0017 amendment 2026-11-10)
# ---------------------------------------------------------------------------


def test_aliases_follow_the_order_the_prompt_first_shows_the_entries(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    aliases = EntryAliases()

    table = text_fields(_verifier_request(), vocab, templates, aliases)["evidence_table"]

    assert [json.loads(line)["entry_id"] for line in table.splitlines()] == ["e1", "e2", "e3"]
    assert aliases.mapping == {"e1": eid(2), "e2": eid(1), "e3": eid(3)}


def test_no_entry_id_reaches_a_text_prompt(vocab: Vocabulary, templates: TemplateSet) -> None:
    fields = text_fields(_verifier_request(), vocab, templates, EntryAliases())

    assert STUDY_HASH not in fields["evidence_table"]


def test_a_reply_s_aliases_become_the_real_ids_and_an_unknown_one_stays_unknown() -> None:
    aliases = EntryAliases()
    first, second = aliases.alias(eid(7)), aliases.alias(eid(8))
    reply = {
        "sentences": [{"text": "A.", "entry_ids": [second, first], "kind": "finding"}],
        "flags": [{"entry_ids": [first, "e9", 3], "reason": "x"}],
    }

    restored = aliases.restore(reply)

    assert restored["sentences"][0]["entry_ids"] == [eid(8), eid(7)]
    # an alias the prompt did not show matches no entry, as an unknown entry ID would not
    assert restored["flags"][0]["entry_ids"] == [eid(7), "e9", 3]
    assert reply["flags"][0]["entry_ids"] == ["e1", "e9", 3]  # the reply itself is unchanged
    assert aliases.restore(None) is None


def test_an_entry_keeps_its_alias_within_one_prompt() -> None:
    aliases = EntryAliases()

    assert [aliases.alias(i) for i in (eid(1), eid(2), eid(1))] == ["e1", "e2", "e1"]


# ---------------------------------------------------------------------------
# guidance and controller
# ---------------------------------------------------------------------------


def _summary() -> StateSummary:
    return StateSummary(
        regions={"pleura": RegionStatus.ASSESSED},
        entries=[EntrySummary(concept="AIR_LEAK", assertion=A.INDETERMINATE, side=Side.RIGHT)],
        open_conflicts=1,
    )


def test_guidance_sees_its_step_the_map_by_distance_and_the_last_steps(
    templates: TemplateSet,
) -> None:
    context = GuidanceContext(
        call_id="g",
        template_id="guidance_v1",
        current_node="decide_pleura",
        state_summary=_summary(),
        recent_steps=[
            PathStep(step=3, node_id="assess_pleura", call_id="c9", outcome=Outcome.OK),
        ],
        subgraph_hops=[["decide_pleura -> zoom: look again"], []],
        decoding=ZERO,
    )

    fields = guidance_fields(context, templates)

    assert fields["current_node"] == "decide_pleura"
    assert fields["subgraph_text"] == "HOP 1\ndecide_pleura -> zoom: look again\n\nHOP 2\nNONE"
    assert json.loads(fields["state_summary"]) == _summary().model_dump(mode="json")
    # no call IDs: they are not content
    assert json.loads(fields["recent_steps"]) == [
        {"step": 3, "node_id": "assess_pleura", "action": None, "outcome": "ok"}
    ]
    with pytest.raises(TemplateError, match="tool_descriptions"):
        fields["tool_descriptions"]  # arm B's; arms D and F pass the subgraph


def test_the_controller_sees_action_ids_and_proceed_s_description(
    templates: TemplateSet,
) -> None:
    """Decision 0017 item 7: IDs only, with one fixed description for proceed."""
    context = ControllerContext(
        call_id="k",
        template_id="controller_v1",
        state_summary=_summary(),
        advice="",
        calls_remaining=7,
        decoding=ZERO,
    )
    admissible = ["zoom_effusion_right", "proceed"]

    fields = controller_fields(context, admissible, templates)

    assert fields["admissible_actions"] == "zoom_effusion_right\nproceed=go on"
    assert fields["advice"] == "NO ADVICE"
    assert fields["calls_available"] == "7"
    assert json.loads(fields["output_schema"]) == controller_schema(admissible)


def test_the_controller_s_schema_names_the_admissible_actions() -> None:
    schema = controller_schema(["a", "proceed"])

    assert schema["properties"]["action"]["enum"] == ["a", "proceed"]
    assert set(schema["required"]) == {"action", "reason"}
    assert "$defs" not in str(schema) and "$ref" not in str(schema)


def test_advice_is_given_as_written(templates: TemplateSet, tmp_path: Path) -> None:
    context = ControllerContext(
        call_id="k",
        template_id="controller_v1",
        state_summary=_summary(),
        advice="Check the right side.",
        calls_remaining=0,
        decoding=ZERO,
    )

    assert controller_fields(context, ["proceed"], templates)["advice"] == "Check the right side."


# ---------------------------------------------------------------------------
# the region-read options of a template set (decision 0020)
# ---------------------------------------------------------------------------

BOTH = {"region_description": True, "region_findings_without_yes_no": True}


@pytest.fixture(scope="module")
def variant(tmp_path_factory: pytest.TempPathFactory) -> TemplateSet:
    return load_template_set(
        template_set_file(tmp_path_factory.mktemp("v") / "v.yaml", options=BOTH)
    )


def _concepts(schema: dict[str, Any], part: str) -> set[tuple[str, str]]:
    items = schema["properties"][part].get("items", {}).get("anyOf", [])
    return {
        (b["properties"]["region"]["const"], b["properties"]["concept"]["const"]) for b in items
    }


def test_a_question_s_concept_is_asked_only_as_a_question(
    vocab: Vocabulary, variant: TemplateSet
) -> None:
    """`region_findings_without_yes_no`: a concept the region asks as a yes/no question is
    neither listed nor offered in the findings; its question stays."""
    fields = vlm_fields(region_request(vocab, ["pleura"]), vocab, variant)

    assert fields["finding_concepts"] == 'OTHER <"right", "left", "bilateral", "n/a">'
    assert fields["yes_no_questions"] == "PLEURAL_FLUID?\nAIR_LEAK?"
    schema = json.loads(fields["output_schema"])
    assert _concepts(schema, "findings") == {("pleura", "OTHER")}
    assert _concepts(schema, "yes_no") == {("pleura", "PLEURAL_FLUID"), ("pleura", "AIR_LEAK")}


def test_a_merged_read_drops_each_region_s_own_questions(
    vocab: Vocabulary, variant: TemplateSet
) -> None:
    fields = vlm_fields(region_request(vocab, ["lung_right", "lung_left"]), vocab, variant)

    assert _concepts(json.loads(fields["output_schema"]), "findings") == {
        ("lung_right", "LUNG_SPOT"),
        ("lung_right", "OTHER"),
        ("lung_left", "LUNG_SPOT"),
        ("lung_left", "OTHER"),
    }
    assert "AIR_LEAK=" not in fields["finding_concepts"]


def test_a_described_reply_begins_with_its_description(
    vocab: Vocabulary, variant: TemplateSet
) -> None:
    """`region_description`: free text, first in the injected schema and required there."""
    schema = json.loads(
        vlm_fields(region_request(vocab, ["heart"]), vocab, variant)["output_schema"]
    )

    assert next(iter(schema["properties"])) == "description"
    assert schema["properties"]["description"] == {"type": "string", "minLength": 1}
    assert schema["required"][0] == "description"


def test_without_options_the_injected_schema_is_the_request_s(
    vocab: Vocabulary, templates: TemplateSet
) -> None:
    fields = vlm_fields(region_request(vocab, ["pleura"]), vocab, templates)

    assert json.loads(fields["output_schema"]) == vocab.region_output_schema(["pleura"])


def test_the_options_leave_other_reads_alone(
    vocab: Vocabulary, templates: TemplateSet, variant: TemplateSet
) -> None:
    request = targeted_request("AIR_LEAK", crop="crop:right")

    assert vlm_fields(request, vocab, variant)["output_schema"] == '{"type": "object"}'
    assert vlm_fields(request, vocab, templates)["output_schema"] == '{"type": "object"}'


# ---------------------------------------------------------------------------
# the checklist option (researcher decision 2026-11-23, task 3d O1)
# ---------------------------------------------------------------------------


def test_the_checklist_offers_not_seen_for_each_listed_concept(
    vocab: Vocabulary, tmp_path: Path
) -> None:
    """One extra branch per region: one of its listed concepts (not OTHER), answered
    not_seen; side and zone are not asked for it."""
    checklist = load_template_set(
        template_set_file(tmp_path / "c.yaml", options={**BOTH, "region_findings_checklist": True})
    )
    fields = vlm_fields(region_request(vocab, ["lung_right", "lung_left"]), vocab, checklist)
    schema = json.loads(fields["output_schema"])

    not_seen = [
        b
        for b in schema["properties"]["findings"]["items"]["anyOf"]
        if b["properties"]["assertion"].get("const") == "not_seen"
    ]
    assert [
        (b["properties"]["region"]["const"], b["properties"]["concept"]["enum"]) for b in not_seen
    ] == [("lung_right", ["LUNG_SPOT"]), ("lung_left", ["LUNG_SPOT"])]
    assert all(set(b["required"]) == {"region", "concept", "assertion"} for b in not_seen)


def test_without_the_checklist_no_branch_offers_not_seen(
    vocab: Vocabulary, variant: TemplateSet
) -> None:
    fields = vlm_fields(region_request(vocab, ["lung_right"]), vocab, variant)

    assert "not_seen" not in fields["output_schema"]


def test_a_region_whose_list_is_only_other_gets_no_checklist_branch(
    vocab: Vocabulary, tmp_path: Path
) -> None:
    """With the yes/no concepts left out, the pleura lists only OTHER: nothing to tick."""
    checklist = load_template_set(
        template_set_file(tmp_path / "c.yaml", options={**BOTH, "region_findings_checklist": True})
    )
    fields = vlm_fields(region_request(vocab, ["pleura"]), vocab, checklist)

    assert "not_seen" not in fields["output_schema"]


# ---------------------------------------------------------------------------
# one item per concept (task 3d iteration 2): `not_seen` is one more assertion of the concept's
# own branch, so the schema offers one item shape per concept
# ---------------------------------------------------------------------------

ONE_ITEM = {**BOTH, "region_findings_checklist": True, "region_checklist_one_item": True}


def _one_item(tmp_path: Path) -> TemplateSet:
    return load_template_set(template_set_file(tmp_path / "o.yaml", options=ONE_ITEM))


def _branches(schema: dict[str, Any]) -> list[dict[str, Any]]:
    branches: list[dict[str, Any]] = schema["properties"]["findings"]["items"]["anyOf"]
    return branches


def test_one_item_offers_not_seen_in_each_listed_concept_s_own_branch(
    vocab: Vocabulary, tmp_path: Path
) -> None:
    fields = vlm_fields(
        region_request(vocab, ["lung_right", "lung_left"]), vocab, _one_item(tmp_path)
    )
    branches = _branches(json.loads(fields["output_schema"]))

    by_concept = {
        (b["properties"]["region"]["const"], b["properties"]["concept"].get("const")): b
        for b in branches
    }
    assert len(by_concept) == len(branches)  # one shape per (region, concept)
    for region in ("lung_right", "lung_left"):
        spot = by_concept[(region, "LUNG_SPOT")]
        assert spot["properties"]["assertion"]["enum"][-1] == "not_seen"
        # side and zone are needed for a concept seen, not for one answered not_seen
        check = Draft202012Validator(spot)
        bare = {"region": region, "concept": "LUNG_SPOT"}
        assert check.is_valid({**bare, "assertion": "not_seen"})
        assert not check.is_valid({**bare, "assertion": "present_definite"})
        other = by_concept[(region, "OTHER")]
        assert "not_seen" not in other["properties"]["assertion"]["enum"]


def test_one_item_without_the_checklist_is_refused(tmp_path: Path) -> None:
    path = template_set_file(
        tmp_path / "x.yaml", options={**BOTH, "region_checklist_one_item": True}
    )

    with pytest.raises(TemplateError, match="region_findings_checklist"):
        load_template_set(path)


def test_the_findings_part_is_other_only_where_a_region_lists_only_other(
    vocab: Vocabulary, tmp_path: Path
) -> None:
    """With the yes/no concepts left out the pleura has nothing to tick: Part 1 asks only for
    OTHER, so the checklist wording never invites an OTHER item."""
    templates = _one_item(tmp_path)

    pleura = vlm_fields(region_request(vocab, ["pleura"]), vocab, templates)["findings_part"]
    lung = vlm_fields(region_request(vocab, ["lung_right"]), vocab, templates)["findings_part"]
    merged = vlm_fields(region_request(vocab, ["lung_right", "pleura"]), vocab, templates)[
        "findings_part"
    ]

    assert pleura.startswith("P1 OTHER ONLY")
    assert lung.startswith("P1 lung_right:") and "LUNG_SPOT" in lung
    assert merged.startswith("P1M:")


# ---------------------------------------------------------------------------
# OTHER at most once per region (task 3d iteration 3)
# ---------------------------------------------------------------------------

OTHER_ONCE = {**ONE_ITEM, "region_other_at_most_once": True}


def _other(region: str) -> dict[str, Any]:
    return {
        "region": region,
        "concept": "OTHER",
        "other_text": "rounded band",
        "assertion": "present_definite",
    }


def test_the_schema_takes_at_most_one_other_item_per_region(
    vocab: Vocabulary, tmp_path: Path
) -> None:
    templates = load_template_set(template_set_file(tmp_path / "x.yaml", options=OTHER_ONCE))
    fields = vlm_fields(region_request(vocab, ["lung_right", "lung_left"]), vocab, templates)
    check = Draft202012Validator(json.loads(fields["output_schema"])["properties"]["findings"])

    assert check.is_valid([])
    assert check.is_valid([_other("lung_right"), _other("lung_left")])
    assert not check.is_valid([_other("lung_right"), _other("lung_right")])


def test_without_the_option_the_schema_takes_several_other_items(
    vocab: Vocabulary, tmp_path: Path
) -> None:
    fields = vlm_fields(region_request(vocab, ["lung_right"]), vocab, _one_item(tmp_path))
    check = Draft202012Validator(json.loads(fields["output_schema"])["properties"]["findings"])

    assert check.is_valid([_other("lung_right"), _other("lung_right")])
