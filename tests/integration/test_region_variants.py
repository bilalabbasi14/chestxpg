"""The region-read prompt variants (decision 0020): V0 is the draft set; V1 begins the reply
with a free-text description; V2 lists "absent" first, says "Report a finding only if you can
see it in this image." and does not repeat a question's concept in the findings list; V3 is
V1 and V2; V4 is V3 with a finding tied to the description and "possible" tied to
present_probable or indeterminate (its heart-width line was dropped on 2026-11-20). Each extends
V0 and changes the region reads only.

Every graph and arm template ID still renders in every variant, the wording passes B8, and a
reply valid against the injected schema parses through the real runner with nothing dropped.
The description is never used: a reply with one gives the same evidence as without."""

import json
from collections.abc import Callable
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from chestxpg.models import TEMPLATE_SET_NAMES, TemplateSet, load_template_set, named_template_set
from chestxpg.validation import lint_blockable_terms, lint_terms, lint_text
from tests.conftest import REPO_ROOT
from tests.integration.test_template_library import (
    _LIST_MARKER,
    _PART,
    _PLACEHOLDER,
    ARM_IDS,
    DRAFT,
    GRAPH_IDS,
    VOCAB,
    Read,
    _base_assess_ids,
    _earlier_state,
    _schema_in,
    _wording,
    assess_node,
)

pytestmark = pytest.mark.integrity

FOLDER = REPO_ROOT / "config" / "templates"
SETS = {name: load_template_set(named_template_set(name, FOLDER)) for name in TEMPLATE_SET_NAMES}
VARIANTS = ["V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "V9"]
DESCRIBED = ["V1", "V3", "V4", "V5", "V6", "V7", "V8", "V9"]
SEEN_ONLY = ["V2", "V3", "V4", "V5", "V6", "V7", "V8", "V9"]
# what a variant changes besides its region reads: V5 rewords guidance and controller (task 3d),
# and V6 to V8 keep V5's
ALSO_CHANGED = {
    "V5": {"guidance_v1", "controller_v1"},
    "V6": {"guidance_v1", "controller_v1"},
    "V7": {"guidance_v1", "controller_v1"},
    "V8": {"guidance_v1", "controller_v1"},
    "V9": {"guidance_v1", "controller_v1"},
}
SEEN_LINE = "Report a finding only if you can see it in this image."
DESCRIPTION_LINE = 'Begin your reply with "description"'
REGION_PREFIX = "assess_region:"
# V4's lines (decision 0020 amendments 2026-11-19 and 2026-11-20)
NAMED_LINE = "Report a finding only if your description names it."
POSSIBLE_LINE = "If your description says possible, use present_probable or indeterminate."
# reads that cover the heart with other regions: none in a graph yet, any merge is valid (B7)
MERGED_HEART_IDS = [
    "assess_region:heart+airway_mediastinum",
    "assess_region:airway_mediastinum+heart",
    "assess_region:airway_mediastinum+heart+bones_soft_tissue",
]


def example_for(schema: dict[str, Any], *, description: bool = True) -> dict[str, Any]:
    """A reply valid against `schema`: per region its first findings branch, every question
    answered absent, and the description when the schema has one."""
    findings, seen = [], set()
    for branch in schema["properties"]["findings"]["items"]["anyOf"]:
        p = branch["properties"]
        region = p["region"]["const"]
        if region in seen or "const" not in p["concept"]:  # a not_seen branch lists an enum
            continue
        concept = p["concept"]["const"]
        seen.add(region)
        item: dict[str, Any] = {"region": region, "concept": concept}
        item["assertion"] = p["assertion"]["enum"][0]
        if concept == "OTHER":
            item["other_text"] = "rounded band"
        if "side" in p:
            item["side"] = p["side"]["enum"][0]
        if "zone" in p:
            item["zone"] = p["zone"]["enum"][0]
        if "severity" in p:
            item["severity"] = p["severity"]["const"]
        findings.append(item)
    yes_no = [
        {
            "region": b["properties"]["region"]["const"],
            "concept": b["properties"]["concept"]["const"],
            "answer": "absent",
        }
        for b in schema["properties"]["yes_no"].get("items", {}).get("anyOf", [])
    ]
    reply: dict[str, Any] = {"findings": findings, "yes_no": yes_no}
    if description and "description" in schema["properties"]:
        reply = {"description": "The region looks as expected.", **reply}
    return reply


def _replying(invalid: list[str], *, description: bool = True) -> Callable[[str, list[Any]], str]:
    def reply(prompt: str, images: list[Any]) -> str:
        schema = _schema_in(prompt)
        answer = example_for(schema, description=description)
        invalid.extend(e.message for e in Draft202012Validator(schema).iter_errors(answer))
        return json.dumps(answer)

    return reply


def _read(templates: TemplateSet, template_id: str, **options: Any) -> tuple[Read, list[str]]:
    invalid: list[str] = []
    read = Read(templates, assess_node(template_id), ["not json", _replying(invalid, **options)])
    return read, invalid


# ---------------------------------------------------------------------------
# the sets
# ---------------------------------------------------------------------------


def test_v0_is_the_draft_set_and_the_variants_extend_it() -> None:
    assert named_template_set("V0", FOLDER) == DRAFT
    for name in VARIANTS:
        assert SETS[name].status == "draft"
        assert SETS[name].id != SETS["V0"].id
        assert SETS[name].sha256 != SETS["V0"].sha256
    assert (
        SETS["V1"].options.region_description,
        SETS["V1"].options.region_findings_without_yes_no,
    ) == (True, False)
    assert (
        SETS["V2"].options.region_description,
        SETS["V2"].options.region_findings_without_yes_no,
    ) == (False, True)
    assert (
        SETS["V3"].options.region_description,
        SETS["V3"].options.region_findings_without_yes_no,
    ) == (True, True)
    assert SETS["V4"].options == SETS["V3"].options


@pytest.mark.parametrize("name", VARIANTS)
def test_only_the_region_reads_differ_from_v0(name: str) -> None:
    others = sorted(
        i
        for i in GRAPH_IDS | ARM_IDS.active
        if not i.startswith((REGION_PREFIX, "arm_b_")) and not SETS["V0"].is_tool(i)
    )
    assert others
    for template_id in others:
        mine, theirs = SETS[name].template(template_id), SETS["V0"].template(template_id)
        changed = (mine.system, mine.user) != (theirs.system, theirs.user)
        assert changed == (template_id in ALSO_CHANGED.get(name, set())), template_id
    assert SETS[name].tools == SETS["V0"].tools


@pytest.mark.parametrize("name", VARIANTS)
def test_the_variant_wording_passes_the_b8_linter(name: str) -> None:
    active, blocked = lint_terms(VOCAB)
    blockable = lint_blockable_terms(VOCAB)
    problems = []
    for where, text in _wording(SETS[name]):
        for line in _PLACEHOLDER.sub("", text).splitlines():
            line = _PART.sub("Part", _LIST_MARKER.sub("", line))
            problems += [
                f"{where}: {p}" for p in lint_text(line, active, blocked, set(), blockable)
            ]

    assert problems == []


# ---------------------------------------------------------------------------
# every region read, in every variant
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", VARIANTS)
@pytest.mark.parametrize("template_id", _base_assess_ids())
def test_every_region_read_renders_and_its_reply_parses(name: str, template_id: str) -> None:
    read, invalid = _read(SETS[name], template_id)

    assert set(read.calls) == {template_id, template_id + ":strict"}
    assert invalid == []
    assert read.ran.outcome.value == "ok"
    assert [f for f in read.ran.failures if f[0] in {"concept_unmapped", "parse_fail"}] == []


@pytest.mark.parametrize("name", DESCRIBED)
@pytest.mark.parametrize(
    "template_id",
    [
        "assess_region:pleura",
        "assess_region:pleura+lung_right+lung_left",
        "assess_region:lung_left:crop_left",
    ],
)
def test_the_reply_begins_with_a_description(name: str, template_id: str) -> None:
    read, _ = _read(SETS[name], template_id)
    prompt = read.calls[template_id]["prompt"]

    assert DESCRIPTION_LINE in prompt
    schema = _schema_in(prompt)
    assert next(iter(schema["properties"])) == "description"
    assert schema["required"][0] == "description"


@pytest.mark.parametrize("name", DESCRIBED)
def test_a_description_changes_nothing_downstream(name: str) -> None:
    """Logged with the reply, never used: the evidence is the same with or without one."""
    described, _ = _read(SETS[name], "assess_region:pleura")
    plain, _ = _read(SETS[name], "assess_region:pleura", description=False)

    assert "description" in described.ran.ctx.calls[-1].parsed_output
    assert described.ran.state.evidence == plain.ran.state.evidence
    assert described.ran.state.evidence  # something was recorded


@pytest.mark.parametrize("name", SEEN_ONLY)
@pytest.mark.parametrize(
    "template_id",
    [
        "assess_region:pleura",
        "assess_region:pleura+lung_right+lung_left",
        "assess_region:lung_left:crop_left",
    ],
)
def test_a_finding_needs_to_be_seen_and_absent_comes_first(name: str, template_id: str) -> None:
    read, _ = _read(SETS[name], template_id)
    prompt = read.calls[template_id]["prompt"]

    assert SEEN_LINE in prompt
    assert prompt.index("- absent:") < prompt.index("- present_definite:")


@pytest.mark.parametrize("name", SEEN_ONLY)
def test_a_question_s_concept_is_not_repeated_in_the_findings(name: str) -> None:
    read, _ = _read(SETS[name], "assess_region:pleura")
    prompt = read.calls["assess_region:pleura"]["prompt"]
    schema = _schema_in(prompt)

    for concept in ("PLEURAL_EFFUSION", "PNEUMOTHORAX"):
        display = VOCAB.concept(concept).display
        assert f"{concept}: {display} (side:" not in prompt  # not listed
        assert f"{concept}: Is there {display}?" in prompt  # still asked
    findings = {
        b["properties"]["concept"]["const"]
        for b in schema["properties"]["findings"]["items"]["anyOf"]
    }
    assert findings == {"OTHER"}


def test_v0_and_v1_still_list_a_question_s_concept_in_the_findings() -> None:
    for name in ("V0", "V1"):
        read, _ = _read(SETS[name], "assess_region:pleura")
        prompt = read.calls["assess_region:pleura"]["prompt"]
        assert f"PLEURAL_EFFUSION: {VOCAB.concept('PLEURAL_EFFUSION').display} (side:" in prompt
        assert SEEN_LINE not in prompt


# ---------------------------------------------------------------------------
# V4: V3 with two lines (decision 0020 amendments 2026-11-19 and 2026-11-20)
# ---------------------------------------------------------------------------


def _without(prompt: str, *lines: str) -> str:
    for line in lines:
        prompt = prompt.replace("\n" + line, "")
    return prompt


@pytest.mark.parametrize("template_id", _base_assess_ids() + MERGED_HEART_IDS)
def test_v4_is_v3_with_its_lines_and_nothing_else(template_id: str) -> None:
    """Both attempts of every region read, the strict retry too."""
    v4, _ = _read(SETS["V4"], template_id)
    v3, _ = _read(SETS["V3"], template_id)

    assert set(v4.calls) == set(v3.calls) == {template_id, template_id + ":strict"}
    for called in v4.calls:
        mine, theirs = v4.calls[called]["prompt"], v3.calls[called]["prompt"]
        assert mine != theirs
        assert _without(mine, NAMED_LINE, POSSIBLE_LINE) == theirs


@pytest.mark.parametrize("template_id", _base_assess_ids() + MERGED_HEART_IDS)
def test_v4_ties_findings_and_possible_to_the_description(template_id: str) -> None:
    read, _ = _read(SETS["V4"], template_id)
    prompt = read.calls[template_id]["prompt"]

    # in Part 1, after the seen-only line and before the concept list
    assert prompt.index("Part 1") < prompt.index(SEEN_LINE) < prompt.index(NAMED_LINE)
    assert prompt.index(NAMED_LINE) < prompt.index("For each finding give:")
    # after the assertion values, which both parts use, and before the schema
    assert prompt.index("- indeterminate:") < prompt.index(POSSIBLE_LINE)
    assert prompt.index(POSSIBLE_LINE) < prompt.index("Reply with JSON")


@pytest.mark.parametrize("template_id", _base_assess_ids() + MERGED_HEART_IDS)
def test_no_v4_read_asks_about_the_heart_s_width(template_id: str) -> None:
    """The width line was dropped (2026-11-20): the heart read is V3's plus V4's two lines."""
    read, _ = _read(SETS["V4"], template_id)

    for called in (template_id, template_id + ":strict"):
        prompt = read.calls[called]["prompt"]
        assert "chest width" not in prompt and "cardiac silhouette" not in prompt


@pytest.mark.parametrize("template_id", MERGED_HEART_IDS)
def test_a_merged_read_with_the_heart_renders_and_its_reply_parses(template_id: str) -> None:
    for name in VARIANTS:
        read, invalid = _read(SETS[name], template_id)
        assert invalid == [], name
        assert read.ran.outcome.value == "ok", name
        assert [f for f in read.ran.failures if f[0] in {"concept_unmapped", "parse_fail"}] == []


# ---------------------------------------------------------------------------
# V5: the checklist (researcher decision 2026-11-23, task 3d O1)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("template_id", _base_assess_ids())
def test_a_v5_reply_answering_every_concept_not_seen_is_valid_and_records_none(
    template_id: str,
) -> None:
    """Every listed concept answered not_seen: valid against the injected schema; the read
    keeps only its yes/no answers, with no failure."""

    def not_seen_reply(prompt: str, images: list[Any]) -> str:
        schema = _schema_in(prompt)
        branches = schema["properties"]["findings"].get("items", {}).get("anyOf", [])
        findings = [
            {"region": b["properties"]["region"]["const"], "concept": c, "assertion": "not_seen"}
            for b in branches
            if b["properties"]["assertion"].get("const") == "not_seen"
            for c in b["properties"]["concept"]["enum"]
        ]
        answer = {**example_for(schema), "findings": findings}
        invalid.extend(e.message for e in Draft202012Validator(schema).iter_errors(answer))
        return json.dumps(answer)

    invalid: list[str] = []
    read = Read(SETS["V5"], assess_node(template_id), [not_seen_reply])

    earlier = {e.entry_id for e in _earlier_state().evidence}
    added = [e for e in read.ran.state.evidence if e.entry_id not in earlier]
    assert invalid == []
    assert read.ran.failures == []
    assert all(e.assertion.value == "absent" for e in added)  # the yes/no answers only


# ---------------------------------------------------------------------------
# V6: V5 with one item per concept and an OTHER-only Part 1 where a region lists only OTHER
# (task 3d iteration 2)
# ---------------------------------------------------------------------------


def _v6() -> TemplateSet:
    return load_template_set(named_template_set("V6", FOLDER))


@pytest.mark.parametrize("template_id", _base_assess_ids())
def test_a_v6_reply_with_one_not_seen_item_per_concept_is_valid_and_records_none(
    template_id: str,
) -> None:
    def not_seen_reply(prompt: str, images: list[Any]) -> str:
        schema = _schema_in(prompt)
        branches = schema["properties"]["findings"].get("items", {}).get("anyOf", [])
        findings = [
            {
                "region": b["properties"]["region"]["const"],
                "concept": b["properties"]["concept"]["const"],
                "assertion": "not_seen",
            }
            for b in branches
            if "not_seen" in b["properties"]["assertion"].get("enum", [])
        ]
        assert all("const" in b["properties"]["concept"] for b in branches)  # one shape each
        answer = {**example_for(schema), "findings": findings}
        invalid.extend(e.message for e in Draft202012Validator(schema).iter_errors(answer))
        return json.dumps(answer)

    invalid: list[str] = []
    read = Read(_v6(), assess_node(template_id), [not_seen_reply])

    earlier = {e.entry_id for e in _earlier_state().evidence}
    added = [e for e in read.ran.state.evidence if e.entry_id not in earlier]
    assert invalid == []
    assert read.ran.failures == []
    assert all(e.assertion.value == "absent" for e in added)


def test_the_v6_pleura_read_asks_only_for_other_in_part_1() -> None:
    """The pleura's concepts are both yes/no questions: no checklist line invites an item."""
    captured: list[str] = []

    def reply(prompt: str, images: list[Any]) -> str:
        captured.append(prompt)
        return json.dumps(example_for(_schema_in(prompt)))

    Read(_v6(), assess_node("assess_region:pleura"), [reply])

    part_1 = captured[0].split("Part 1 —")[1].split("Part 2 —")[0]
    assert "Give one item for each concept" not in part_1
    assert "OTHER" in part_1 and "not_seen" not in part_1


def test_v6_is_v5_with_one_item_per_concept() -> None:
    v5, v6 = SETS["V5"], _v6()

    assert v6.status == "draft"
    assert v6.options == v5.options.model_copy(update={"region_checklist_one_item": True})
    for template_id in ALSO_CHANGED["V5"]:
        assert v6.template(template_id).user == v5.template(template_id).user
        assert v6.template(template_id).system == v5.template(template_id).system


def test_v6_asks_exactly_one_item_per_concept() -> None:
    v6 = _v6()
    for key in ("assess_region:*", "assess_region:*+*", "assess_region:*:crop_*"):
        assert "{findings_part}" in v6.template(key).user, key
    for name in ("findings_part", "findings_part_merged"):
        assert "exactly one item" in v6.fragments[name], name


# ---------------------------------------------------------------------------
# V7: V6 with OTHER at most once per region (task 3d iteration 3)
# ---------------------------------------------------------------------------


def _v7() -> TemplateSet:
    return load_template_set(named_template_set("V7", FOLDER))


def test_v7_is_v6_with_other_at_most_once() -> None:
    v6, v7 = _v6(), _v7()

    assert v7.status == "draft"
    assert v7.options == v6.options.model_copy(update={"region_other_at_most_once": True})
    for template_id in ALSO_CHANGED["V6"]:
        assert v7.template(template_id).user == v6.template(template_id).user
    assert "at most once" in v7.fragments["other_rule"]
    assert "at most once" in v7.template("assess_region:*+*").user


# ---------------------------------------------------------------------------
# V8: V7 with an OTHER-only Part 1 that does not name Part 2 (vocabulary v0.3: the airway read
# asks no question; task 3d round 2)
# ---------------------------------------------------------------------------


def _v8() -> TemplateSet:
    return load_template_set(named_template_set("V8", FOLDER))


def test_v8_is_v7_with_a_neutral_other_only_part_1() -> None:
    v7, v8 = _v7(), _v8()

    assert v8.options == v7.options
    changed = {
        name
        for name in v7.fragments.keys() | v8.fragments.keys()
        if v7.fragments.get(name) != v8.fragments.get(name)
    }
    assert changed == {"findings_part_other_only", "findings_part_other_only_merged"}
    for name in changed:
        assert "Part 2" not in v8.fragments[name], name


def test_the_v8_airway_read_asks_only_for_other_and_has_no_part_2() -> None:
    captured: list[str] = []

    def reply(prompt: str, images: list[Any]) -> str:
        captured.append(prompt)
        return json.dumps(example_for(_schema_in(prompt)))

    Read(_v8(), assess_node("assess_region:airway_mediastinum"), [reply])

    assert "Part 2" not in captured[0]
    assert "Give exactly one item" not in captured[0]


# ---------------------------------------------------------------------------
# V9: V8 with an OTHER-only Part 1 that asks for the decision first and names the empty list
# (task 3d round 2: the airway read kept one OTHER item in 50 of 50 reads)
# ---------------------------------------------------------------------------


def _v9() -> TemplateSet:
    return load_template_set(named_template_set("V9", FOLDER))


def test_v9_is_v8_with_a_decision_first_other_only_part_1() -> None:
    v8, v9 = _v8(), _v9()

    assert v9.options == v8.options
    changed = {
        name
        for name in v8.fragments.keys() | v9.fragments.keys()
        if v8.fragments.get(name) != v9.fragments.get(name)
    }
    assert changed == {"findings_part_other_only", "findings_part_other_only_merged"}
    assert v9.templates.keys() == v8.templates.keys()
    for key, template in v8.templates.items():
        assert v9.templates[key].user == template.user, key
    for name in changed:
        text = v9.fragments[name]
        assert text.startswith("First decide"), name
        assert '"findings": []' in text, name
        assert "not an abnormality" in text, name
        assert "Part 2" not in text, name


def test_the_v9_airway_read_names_the_empty_list_and_parses_one() -> None:
    captured: list[str] = []

    def reply(prompt: str, images: list[Any]) -> str:
        captured.append(prompt)
        return json.dumps({"description": "A description.", "findings": [], "yes_no": []})

    read = Read(_v9(), assess_node("assess_region:airway_mediastinum"), [reply])

    assert '"findings": []' in captured[0]
    assert "Part 2" not in captured[0]
    assert read.ran.failures == []
    assert read.ran.state.evidence == _earlier_state().evidence
