"""The draft prompt template library (spec v0.7 §2, §3.2, §4.3, §5.1-5.5, §9.1, §9.4; decision
0017) on the real draft vocabulary and the seed graph: the implementation checklist of the
template design v0.1 (§14).

- Every manifest ID has a template (or is a tool) and every template serves a manifest ID.
- Every template renders for every region, concept and crop it applies to, through the real
  runners.
- The wording passes the B8 linter; no rendered prompt holds a blocked term.
- The verifier and final-check variants share one text (G7).
- No read sees another read's answer (G3).
- Synthetic example replies, valid against the schemas the prompts inject, parse through the
  real parsers, end to end."""

import hashlib
import json
import re
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from chestxpg.arms import ARM_A_TEMPLATE_ID
from chestxpg.backends.types import DecodingParams, TextLLMRole, VLMFreeTextRequest
from chestxpg.enums import Arm, Assertion, Outcome, RegionStatus, Side, Split, Zone
from chestxpg.executor import Backends, ExecutorConfig, StudyInput, execute
from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    RunnerConfig,
    load_classifier_table,
    plan_report,
    standard_runners,
)
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import (
    AssessRegionNode,
    Graph,
    NodeType,
    ProbeNode,
    QualityCheckNode,
    ZoomNode,
)
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.models import (
    TEMPLATE_SET_NAMES,
    ModelConfig,
    ModelController,
    ModelGuidance,
    ModelTextLLM,
    ModelVLM,
    NoClassifier,
    RoleTextLLM,
    TemplateError,
    TemplateSet,
    load_template_set,
    named_template_set,
)
from chestxpg.state import EvidenceEntry, Quality, RegionState, State
from chestxpg.validation import (
    DEFAULT_ARM_TEMPLATE_MANIFEST,
    DEFAULT_TEMPLATE_MANIFEST,
    INPUT_CROP_SIDES,
    lint_blockable_terms,
    lint_terms,
    lint_text,
    load_arm_template_ids,
    load_template_ids,
)
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.engines import FakeEngine
from tests.fakes.tracer import StepRecordingTracer
from tests.unit.executor.runners.conftest import Ran, run_node

pytestmark = pytest.mark.integrity

DRAFT = REPO_ROOT / "config" / "templates" / "templates_v0.1.yaml"
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
SEED = GraphRegistry(REPO_ROOT / DEFAULT_REGISTRY_DIR).get("seed-v0-draft")
GRAPH_IDS = load_template_ids(REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST)
ARM_IDS = load_arm_template_ids(REPO_ROOT / DEFAULT_ARM_TEMPLATE_MANIFEST)
ARM_B_PREFIX = "arm_b_"
VLM_MODEL = ModelConfig.from_mapping(
    {"family": "qwen2.5-vl", "model_id": "Qwen/Qwen2.5-VL-7B-Instruct", "revision": "a" * 40}
)
A = Assertion
# An earlier read's answer, by its OTHER text and IDs: no later read may see it (G3).
MARKER = "zzmarker"
# a hashed study ID, as in a real run: call and entry IDs begin with it, and no prompt may
# show one (decision 0017 amendment 2026-11-10)
STUDY_ID = hashlib.sha256(b"synthetic study").hexdigest()
HEX64 = re.compile(r"[0-9a-f]{64}")
SCHEMA_INTRO = "matching this schema"


@pytest.fixture(scope="module")
def templates() -> TemplateSet:
    return load_template_set(DRAFT)


def _image(image_ref: str, crop: str | None) -> str:
    return f"image {crop or 'full'}"


def _schema_in(prompt: str) -> dict[str, Any]:
    """The schema a prompt injects: the JSON line after "... matching this schema"."""
    rest = prompt[prompt.index(SCHEMA_INTRO) :]
    line = next(line for line in rest.splitlines() if line.startswith("{"))
    schema: dict[str, Any] = json.loads(line)
    return schema


# ---------------------------------------------------------------------------
# synthetic example replies (template design §14.4), each valid against its injected schema
# ---------------------------------------------------------------------------

QUALITY_EXAMPLE = {
    "projection": "PA",
    "rotation": "none",
    "inspiration": "adequate",
    "penetration": "adequate",
    "affected_regions": [{"region": "pleura", "reason": "cut_off"}],
}


def region_example(covers: list[str], crop: str | None) -> dict[str, Any]:
    """One finding, one OTHER and every yes/no answer per covered region."""
    side = INPUT_CROP_SIDES.get(crop or "full_image")
    findings: list[dict[str, Any]] = []
    yes_no: list[dict[str, Any]] = []
    for region in covers:
        question_set = VOCAB.question_set(region)
        first = question_set.finding_concepts[0]
        if first != "OTHER":  # a region may list only OTHER (the airway, vocabulary v0.3)
            findings.append(
                {
                    "region": region,
                    "concept": first,
                    "assertion": "present_probable",
                    "side": VOCAB.allowed_sides(region, first, crop_side=side)[0],
                    "zone": VOCAB.allowed_zones(first)[0],
                }
            )
        other_side = VOCAB.allowed_sides(region, "OTHER", crop_side=side)[0]
        findings.append(
            {
                "region": region,
                "concept": "OTHER",
                "other_text": "rounded band",
                "assertion": "indeterminate",
                "side": other_side,
            }
        )
        yes_no += [
            {"region": region, "concept": c, "answer": "absent"}
            for c in question_set.yes_no_concepts
        ]
    return {"findings": findings, "yes_no": yes_no}


def targeted_example(side: str | None) -> dict[str, Any]:
    return {"assertion": "present_probable", **({"side": side} if side else {})}


# ---------------------------------------------------------------------------
# every VLM read, through the real runners, on a state that already holds answers
# ---------------------------------------------------------------------------


def _earlier_state() -> State:
    earlier = [
        EvidenceEntry(
            entry_id=f"{STUDY_ID}:a1:c1:0",
            concept="OTHER",
            other_text=f"{MARKER} band",
            assertion=A.PRESENT_PROBABLE,
            side=Side.RIGHT,
            zone=Zone.NA,
            severity="n/a",
            region="lung_right",
            source_node="assess_lung_right",
            input="full_image",
            call_id=f"{STUDY_ID}:a1:c1",
        ),
        EvidenceEntry(
            entry_id=f"{STUDY_ID}:a1:c2:0",
            concept="PLEURAL_EFFUSION",
            assertion=A.PRESENT_DEFINITE,
            side=Side.LEFT,
            zone=Zone.NA,
            severity="n/a",
            region="pleura",
            source_node="assess_pleura",
            input="full_image",
            call_id=f"{STUDY_ID}:a1:c2",
        ),
    ]
    return State(
        study_id=STUDY_ID,
        split=Split.PILOT,
        arm=Arm.D,
        graph_id=SEED.graph_id,
        vocabulary_version="v0.2",
        image_ref="img",
        regions={r: RegionState(status=RegionStatus.ASSESSED) for r in VOCAB.region_ids()},
        evidence=earlier,
        quality=Quality(flags=["pleura"]),
    )


ASSESS_OPERATION = next(n for n in SEED.nodes if isinstance(n, AssessRegionNode)).operation


def assess_node(template_id: str) -> AssessRegionNode:
    covers_text, _, crop = template_id.removeprefix("assess_region:").partition(":crop_")
    covers = covers_text.split("+")
    return AssessRegionNode(
        id="assess_under_test",
        type=NodeType.ASSESS_REGION,
        covers=covers,
        operation=ASSESS_OPERATION,
        input=f"crop:{crop}" if crop else "full_image",
        prompt_template=template_id,
        output_schema="region_findings_v2:" + "+".join(covers),
        max_calls=2,
    )


class Read:
    """One node visit on the draft set: the outcome and the engine's calls by template ID."""

    def __init__(self, templates: TemplateSet, node: Any, replies: list[str]) -> None:
        self.engine = FakeEngine(VLM_MODEL, replies)
        vlm = ModelVLM(self.engine, templates, _image, VOCAB)
        self.ran: Ran = run_node(VOCAB, SEED, node, _earlier_state(), make_backends(vlm=vlm))
        self.calls = {
            record.template_id: call
            for record, call in zip(self.ran.ctx.calls, self.engine.calls, strict=True)
        }


def _base_assess_ids() -> list[str]:
    return sorted(i for i in GRAPH_IDS if i.startswith("assess_region:") and ":strict" not in i)


def _zoom_cases() -> list[tuple[str, str]]:
    cases = []
    for template_id in sorted(i for i in GRAPH_IDS if i.startswith("zoom:")):
        concept = template_id.removeprefix("zoom:")
        for crop, side in (("crop:right", Side.RIGHT), ("crop:left", Side.LEFT)):
            if any(
                concept in VOCAB.question_set(r).finding_concepts
                and side.value in VOCAB.allowed_sides(r, "OTHER")
                for r in VOCAB.region_ids()
            ):
                cases.append((template_id, crop))
    return cases


@pytest.fixture(scope="module")
def reads(templates: TemplateSet) -> dict[str, Read]:
    """Every graph VLM template ID (strict retries included) rendered through its runner."""
    out: dict[str, Read] = {}
    for template_id in _base_assess_ids():
        node = assess_node(template_id)
        example = json.dumps(region_example(node.covers, node.input))
        out[template_id] = Read(templates, node, ["not json", example])  # base, then strict
    for template_id, crop in _zoom_cases():
        node = ZoomNode(
            id="zoom_under_test", type=NodeType.ZOOM, concept=template_id[5:], crop=crop
        )
        side = INPUT_CROP_SIDES[crop]
        reply = json.dumps(targeted_example(side.value if side else None))
        out[f"{template_id}@{crop}"] = Read(templates, node, [reply])
    for template_id in sorted(i for i in GRAPH_IDS if i.startswith("probe:")):
        node = ProbeNode(id="probe_under_test", type=NodeType.PROBE, concept=template_id[6:], k=3)
        out[template_id] = Read(templates, node, [json.dumps(targeted_example(None))])
    quality = QualityCheckNode(id="quality_check", type=NodeType.QUALITY_CHECK)
    out["quality_v1"] = Read(templates, quality, [json.dumps(QUALITY_EXAMPLE)])
    return out


def _vlm_prompts(reads: dict[str, Read]) -> list[tuple[str, dict[str, Any]]]:
    return [(key, call) for key, read in reads.items() for call in read.engine.calls]


# ---------------------------------------------------------------------------
# one study through the seed graph, every role on the draft set
# ---------------------------------------------------------------------------


class SeedStudy:
    """The seed graph on one image with every model a fake engine replying to each prompt
    with an example valid against the schema the prompt injects. The right lung's read
    leaves an indeterminate consolidation (so DECIDE may zoom) and an OTHER finding whose
    text is the marker."""

    def __init__(self, templates: TemplateSet) -> None:
        self.invalid: list[str] = []
        self.engine = FakeEngine(VLM_MODEL, [self.reply])
        # one engine serves every role, as the VLM in text mode does (no image is decoded)
        backends = Backends(
            vlm=ModelVLM(self.engine, templates, _image, VOCAB),
            guidance=ModelGuidance(self.engine, templates),
            controller=ModelController(self.engine, templates),
            classifier=NoClassifier(),
            text_llm=RoleTextLLM(
                {role: ModelTextLLM(self.engine, templates, VOCAB) for role in TextLLMRole}
            ),
        )
        graph: Graph = SEED.model_copy(
            update={
                "budget": SEED.budget.model_copy(
                    update={"max_calls": 30, "reserved_for_guaranteed": 16}
                )
            }
        )
        table = load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, VOCAB)
        self.tracer = StepRecordingTracer()
        self.state = execute(
            graph,
            StudyInput(study_id=STUDY_ID, split=Split.PILOT, arm=Arm.D, image_ref="f" * 64),
            vocabulary=VOCAB,
            backends=backends,
            tracer=self.tracer,
            runners=standard_runners(VOCAB, RunnerConfig(classifier_table=table)),
            config=ExecutorConfig(run_id="template-library"),
        )

    def _checked(self, prompt: str, reply: dict[str, Any]) -> str:
        errors = [e.message for e in Draft202012Validator(_schema_in(prompt)).iter_errors(reply)]
        if errors:
            self.invalid.append(f"{reply}: {errors}")
        return json.dumps(reply)

    def reply(self, prompt: str, images: list[Any]) -> str:
        if "technical quality" in prompt:
            return self._checked(prompt, QUALITY_EXAMPLE)
        if "Part 1" in prompt:
            region = re.search(r'- region: "([a-z_]+)"', prompt)
            assert region, prompt
            return self._checked(prompt, self._region_reply(region.group(1), prompt))
        if "Question: Is there" in prompt:
            side = re.search(r"patient's (right|left) hemithorax", prompt)
            return self._checked(prompt, targeted_example(side.group(1) if side else None))
        if "Procedure map" in prompt:
            return "Run the optional check on the crop before moving on.\nSuggested action: none"
        if "Available actions:" in prompt:
            block = prompt.split("Available actions:\n", 1)[1].split("\n\n", 1)[0]
            options = [line.split(":")[0] for line in block.splitlines()]
            action = next((o for o in options if o != "proceed"), "proceed")
            reply = {"action": action, "reason": "An optional check is available."}
            return self._checked(prompt, reply)
        if "inconsistent with each other" in prompt:
            return self._checked(prompt, {"flags": []})
        if "contradict each other" in prompt:
            reply = {"contradiction": False, "sentence_indices": [], "reason": ""}
            return self._checked(prompt, reply)
        raise AssertionError(f"no example reply for: {prompt[:80]!r}")

    @staticmethod
    def _region_reply(region: str, prompt: str) -> dict[str, Any]:
        yes_no = re.findall(r"^([A-Z_]+): Is there ", prompt, flags=re.MULTILINE)
        reply: dict[str, Any] = {
            "findings": [],
            "yes_no": [{"region": region, "concept": c, "answer": "absent"} for c in yes_no],
        }
        if region == "lung_right":
            reply["yes_no"] = [a for a in reply["yes_no"] if a["concept"] != "CONSOLIDATION"]
            reply["findings"] = [
                {
                    "region": region,
                    "concept": "CONSOLIDATION",
                    "assertion": "indeterminate",
                    "side": "right",
                    "zone": VOCAB.allowed_zones("CONSOLIDATION")[0],
                },
                {
                    "region": region,
                    "concept": "OTHER",
                    "other_text": f"{MARKER} band",
                    "assertion": "present_probable",
                    "side": "right",
                },
            ]
        return reply


@pytest.fixture(scope="module")
def study(templates: TemplateSet) -> SeedStudy:
    return SeedStudy(templates)


# ---------------------------------------------------------------------------
# the set and the manifests
# ---------------------------------------------------------------------------


def test_the_set_is_a_draft_that_needs_no_placeholder_permission(templates: TemplateSet) -> None:
    assert (templates.id, templates.status) == ("templates-v0.1", "draft")


def test_every_manifest_id_has_a_template_and_every_template_an_id(
    templates: TemplateSet,
) -> None:
    # arm B's templates are in their own set (decision 0021), not in the base set
    base_ids = GRAPH_IDS | {i for i in ARM_IDS.active if not i.startswith(ARM_B_PREFIX)}
    used = {templates.template(i).key for i in base_ids if not templates.is_tool(i)}

    assert set(templates.templates) <= used
    assert templates.tools == {"second_read_v1": "classifier"}
    assert "second_read_v1" in GRAPH_IDS


def test_arm_b_s_templates_are_in_their_own_set_only(templates: TemplateSet) -> None:
    """Decision 0021: arm B's IDs are active and their wording is in arm_b_v1.yaml, which adds
    exactly them to the base set; the base set and the frozen set have none of them."""
    from chestxpg.models import load_template_set

    arm_b = {i for i in ARM_IDS.active if i.startswith(ARM_B_PREFIX)}
    assert ARM_IDS.provisional == frozenset()
    b_set = load_template_set(REPO_ROOT / "config" / "templates" / "arm_b_v1.yaml")
    assert set(b_set.templates) - set(templates.templates) == arm_b
    frozen = load_template_set(REPO_ROOT / "config" / "templates" / "region_v8.yaml")
    for template_id in arm_b:
        b_set.template(template_id)
        for other in (templates, frozen):
            with pytest.raises(TemplateError):
                other.template(template_id)


@pytest.mark.parametrize("template_id", ["report_writer_v1", "final_check:F2", "final_check:F4"])
def test_the_retired_templates_are_gone(templates: TemplateSet, template_id: str) -> None:
    """Spec v0.7.3 §2.5: no writer template (the report is rendered in code), and the
    final check's single variant F1."""
    assert template_id not in GRAPH_IDS
    with pytest.raises(TemplateError):
        templates.template(template_id)


def test_the_report_s_region_order_is_the_seed_s() -> None:
    """Spec v0.7.3 §2.1: the fixed section order is the coverage list (DR-0012 D1), the
    vocabulary's region order, which the seed reads in; no template carries it (T3 is
    superseded)."""
    seed_order = [n.covers[0] for n in SEED.nodes if isinstance(n, AssessRegionNode)]

    assert seed_order == VOCAB.region_ids() == SEED.coverage_list
    assert "report_region_order" not in DRAFT.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# rendering every read
# ---------------------------------------------------------------------------


def test_every_vlm_template_renders_and_its_example_parses(reads: dict[str, Read]) -> None:
    covered = {template_id for read in reads.values() for template_id in read.calls}

    assert covered >= {
        i for i in GRAPH_IDS if i.split(":")[0] in {"assess_region", "zoom", "probe"}
    }
    assert "quality_v1" in covered
    for key, read in reads.items():
        assert read.ran.outcome is Outcome.OK, key
        assert [f for f in read.ran.failures if f[0] in {"concept_unmapped", "parse_fail"}] == [], (
            key
        )


def test_a_single_region_read_follows_the_design(reads: dict[str, Read]) -> None:
    call = reads["assess_region:pleura"].calls["assess_region:pleura"]
    prompt = call["prompt"]

    assert "patient's right and left" in call["system"]  # G4
    assert prompt.startswith("Review this region of the radiograph: pleura.")
    assert "It covers: pleural spaces, costophrenic angles, diaphragm." in prompt
    assert "Image quality note: assessment of pleura may be limited" in prompt
    for concept in ("PLEURAL_EFFUSION", "PNEUMOTHORAX"):
        assert f"{concept}: {VOCAB.concept(concept).display}" in prompt
        assert f"{concept}: Is there {VOCAB.concept(concept).display}?" in prompt
    # OTHER is explained apart; its line gives its sides only (amendment 2026-11-13)
    assert '\nOTHER (side: "right", "left", "bilateral", "n/a")\n' in prompt
    assert '- region: "pleura"' in prompt  # decision 0017, implementation item a
    assert "- side: one of the sides listed with its concept" in prompt
    assert 'use "n/a", where it is listed,' in prompt
    assert "at most 8 words" in prompt  # the vocabulary's OTHER limit
    assert _schema_in(prompt) == VOCAB.region_output_schema(["pleura"])


def test_the_quality_note_is_left_out_when_no_covered_region_is_flagged(
    reads: dict[str, Read],
) -> None:
    prompt = reads["assess_region:heart"].calls["assess_region:heart"]["prompt"]

    assert "Image quality note" not in prompt
    assert "\n\n\n" not in prompt


def test_a_merged_read_lists_concepts_and_questions_per_region(reads: dict[str, Read]) -> None:
    template_id = "assess_region:pleura+lung_right+lung_left"
    prompt = reads[template_id].calls[template_id]["prompt"]

    covers = ["pleura", "lung_right", "lung_left"]
    asking = [r for r in covers if "PNEUMOTHORAX" in VOCAB.question_set(r).yes_no_concepts]
    display = VOCAB.concept("PNEUMOTHORAX").display

    assert prompt.startswith(
        "Review these regions of the radiograph: pleura, right lung, left lung."
    )
    assert prompt.count("Region lung_right (right lung):") == 2  # Part 1 and Part 2
    assert len(asking) > 1  # a question asked in several regions is asked once per region
    assert prompt.count(f"PNEUMOTHORAX: Is there {display}?") == len(asking)
    assert "region: the ID of the region" in prompt


def test_a_crop_read_names_the_patient_s_side_and_drops_the_n_a_line(
    reads: dict[str, Read],
) -> None:
    template_id = "assess_region:lung_left:crop_left"
    prompt = reads[template_id].calls[template_id]["prompt"]

    assert "This image shows only the patient's left hemithorax" in prompt
    assert 'Use side "left"\nfor every finding.' in prompt
    assert 'use "n/a", where it is listed,' not in prompt  # implementation item b
    assert '- region: "lung_left"' in prompt


# sides and zones per concept (decision 0017 amendment 2026-11-13)
_HEADING = re.compile(r"^Region ([a-z_]+) \(.+\):$")
_CONCEPT_LINE = re.compile(r"^([A-Z_]+): .+ \(side: (.+); zone: (.+)\)$")
_OTHER_LINE = re.compile(r"^OTHER \(side: (.+)\)$")
_QUOTED = re.compile(r'"([^"]+)"')
Offered = dict[tuple[str, str], tuple[list[str], list[str] | None]]


def _offered(prompt: str, covers: list[str]) -> Offered:
    """Part 1's lines: (region, concept) -> the sides and zones each offers (none for
    OTHER, which has no zone)."""
    part_1 = prompt[prompt.index("Part 1") :].split("Part 2")[0]
    region = covers[0]
    offered: Offered = {}
    for line in part_1.splitlines():
        if heading := _HEADING.match(line):
            region = heading[1]
        elif concept := _CONCEPT_LINE.match(line):
            sides, zones = _QUOTED.findall(concept[2]), _QUOTED.findall(concept[3])
            offered[(region, concept[1])] = (sides, zones)
        elif other := _OTHER_LINE.match(line):
            offered[(region, "OTHER")] = (_QUOTED.findall(other[1]), None)
    return offered


def _accepted(schema: dict[str, Any]) -> Offered:
    """The findings branches: (region, concept) -> the sides and zones each accepts. Where
    the side is optional (OTHER), the item parser reads "n/a" as no side."""
    accepted: Offered = {}
    for branch in schema["properties"]["findings"]["items"]["anyOf"]:
        p = branch["properties"]
        sides = list(p["side"]["enum"])
        if "side" not in branch["required"] and "n/a" not in sides:
            sides.append("n/a")
        zones = p["zone"]["enum"] if "zone" in p else None
        accepted[(p["region"]["const"], p["concept"]["const"])] = (sides, zones)
    return accepted


def test_every_region_read_offers_each_concept_its_own_sides_and_zones(
    reads: dict[str, Read],
) -> None:
    """Each line offers exactly what the injected schema accepts for its concept, in every
    region read: single, merged and crop variants, strict retries included. The combined
    listing offered values some concepts do not take."""
    checked = 0
    for key, read in reads.items():
        if not key.startswith("assess_region:"):
            continue
        covers = assess_node(key).covers
        for template_id, call in read.calls.items():
            prompt = call["prompt"]
            assert _offered(prompt, covers) == _accepted(_schema_in(prompt)), template_id
            checked += 1

    assert checked == 2 * len(_base_assess_ids())  # each base read and its strict retry


def test_the_values_the_smoke_test_dropped_are_no_longer_offered(
    reads: dict[str, Read],
) -> None:
    """The smoke test of 2026-11-12 dropped pleural effusions given a zone ("upper",
    "lower") and enlarged cardiomediastinal silhouettes given the side "midline": the
    combined listings offered both. (From vocabulary v0.3 only the heart read asks the
    silhouette.)"""
    pleura = reads["assess_region:pleura"].calls["assess_region:pleura"]["prompt"]
    heart_id = "assess_region:heart"
    heart = reads[heart_id].calls[heart_id]["prompt"]
    effusion = VOCAB.concept("PLEURAL_EFFUSION").display
    silhouette = VOCAB.concept("ENLARGED_CARDIOMEDIASTINUM").display

    assert (
        f'PLEURAL_EFFUSION: {effusion} (side: "right", "left", "bilateral", "n/a"; zone: "n/a")'
    ) in pleura
    assert f'ENLARGED_CARDIOMEDIASTINUM: {silhouette} (side: "n/a"; zone: "n/a")' in heart


def test_every_concept_s_zones_include_n_a_as_the_zone_wording_says() -> None:
    """The region templates ask for a zone "where it applies, otherwise "n/a""."""
    for concept in VOCAB.active_concept_ids():
        assert "n/a" in VOCAB.allowed_zones(concept), concept


def test_a_strict_retry_is_the_base_prompt_after_the_strict_block(
    reads: dict[str, Read], templates: TemplateSet
) -> None:
    for template_id in _base_assess_ids():
        calls = reads[template_id].calls
        strict = calls[template_id + ":strict"]
        assert (
            strict["prompt"]
            == templates.fragment("strict_retry") + "\n\n" + calls[template_id]["prompt"]
        )
        assert strict["system"] == calls[template_id]["system"]


def test_a_zoom_asks_one_question_on_the_crop(reads: dict[str, Read]) -> None:
    prompt = reads["zoom:PNEUMOTHORAX@crop:right"].calls["zoom:PNEUMOTHORAX"]["prompt"]

    assert prompt.startswith("This image shows only the patient's right hemithorax")
    display = VOCAB.concept("PNEUMOTHORAX").display
    assert f"Question: Is there {display} (PNEUMOTHORAX) in this image?" in prompt
    assert 'side: "right" if present, otherwise omit' in prompt
    assert "re-examine" not in prompt.lower()


def test_a_probe_asks_the_same_question_every_draw(reads: dict[str, Read]) -> None:
    read = reads["probe:PLEURAL_EFFUSION"]
    prompts = {(c["system"], c["prompt"]) for c in read.engine.calls}

    assert len(read.engine.calls) == 3 and len(prompts) == 1
    (_system, prompt) = prompts.pop()
    assert "hemithorax" not in prompt
    assert '"right", "left", "bilateral"' in prompt


def test_the_quality_wording_lists_the_schema_s_values(reads: dict[str, Read]) -> None:
    prompt = reads["quality_v1"].calls["quality_v1"]["prompt"]
    schema = _schema_in(prompt)

    for field in ("projection", "rotation", "inspiration", "penetration"):
        line = next(line for line in prompt.splitlines() if line.startswith(f"- {field}:"))
        assert re.findall(r'"([^"]+)"', line) == schema["properties"][field]["enum"]
    for region in VOCAB.region_ids():
        assert f"{region}: {VOCAB.region_display(region)}" in prompt


def test_the_quality_wording_asks_each_flag_for_a_reason_from_the_schema_s_list(
    reads: dict[str, Read],
) -> None:
    """Decision 0010 amendment 2026-11-20: a flag is a region with a reason."""
    prompt = reads["quality_v1"].calls["quality_v1"]["prompt"]
    flag = _schema_in(prompt)["properties"]["affected_regions"]["items"]
    part = prompt[prompt.index("- affected_regions:") : prompt.index("Regions:")]

    assert '{"region": "<region ID>", "reason": "<reason>"}' in part
    listed = re.findall(r'^\s+- "([a-z_]+)": ', part, flags=re.MULTILINE)
    assert listed == flag["properties"]["reason"]["enum"]
    assert "Use [] if none." in part


def test_no_read_asks_for_a_severity(reads: dict[str, Read]) -> None:
    """D13: no severity scale is approved, so code sets n/a (decision 0004 amendment
    2026-11-20); neither the wording nor the injected schema asks for one."""
    for key, call in _vlm_prompts(reads):
        assert "severity" not in call["prompt"].lower(), key


def test_no_read_asks_for_a_severity_in_any_variant() -> None:
    for name in TEMPLATE_SET_NAMES:
        text = named_template_set(name, REPO_ROOT / "config" / "templates").read_text(
            encoding="utf-8"
        )
        assert "severity" not in text.lower(), name


def test_no_read_sees_another_read_s_answer(reads: dict[str, Read]) -> None:
    """G3, §5.1: the state holds earlier answers; no read's prompt shows any of them."""
    for key, call in _vlm_prompts(reads):
        text = (call["system"] or "") + call["prompt"]
        assert MARKER not in text and STUDY_ID not in text, key


# ---------------------------------------------------------------------------
# the text roles and arm A
# ---------------------------------------------------------------------------


def test_the_seed_study_runs_on_the_draft_set_and_every_example_parses(study: SeedStudy) -> None:
    assert study.invalid == []
    assert {c.status for c in study.tracer.calls} == {Outcome.OK}
    assert study.state.report is not None and study.state.report.source == "writer"
    # rendered in code from the evidence: the report cites the real entries and traces
    assert study.state.report.final_check.traceability is True
    assert study.state.report.sentences == plan_report(study.state, VOCAB)
    cited = {i for s in study.state.report.sentences for i in s.entry_ids}
    assert cited and cited <= {e.entry_id for e in study.state.evidence}
    assert "zoom_consolidation_right" in [s.node_id for s in study.state.path]
    assert any(e.other_text == f"{MARKER} band" for e in study.state.evidence)


def test_no_read_in_the_study_sees_an_earlier_answer(study: SeedStudy) -> None:
    """G3 end to end: after the right lung's read, no image prompt shows its OTHER text."""
    image_calls = [c for c in study.engine.calls if c["images"]]
    first = next(i for i, c in enumerate(image_calls) if '- region: "lung_right"' in c["prompt"])

    assert len(image_calls) > first + 1
    for call in image_calls[first + 1 :]:
        assert MARKER not in call["prompt"]
    for call in image_calls:
        assert STUDY_ID not in call["prompt"]


TEXT_ROLE_MARKS = (
    "Procedure map",
    "Available actions:",
)


def test_text_models_never_see_an_image(study: SeedStudy) -> None:
    """I3: the guidance and controller calls carry no image (the verifier and the final check
    make no call: researcher decisions 2026-11-23 and 2026-11-19)."""
    text_calls = [
        c for c in study.engine.calls if any(mark in c["prompt"] for mark in TEXT_ROLE_MARKS)
    ]

    assert {m for m in TEXT_ROLE_MARKS for c in text_calls if m in c["prompt"]} == set(
        TEXT_ROLE_MARKS
    )
    assert all(c["images"] == [] for c in text_calls)


def test_guidance_and_controller_see_what_the_design_gives_them(study: SeedStudy) -> None:
    guidance = next(c for c in study.engine.calls if "Procedure map" in c["prompt"])
    controller = next(c for c in study.engine.calls if "Available actions:" in c["prompt"])

    assert guidance["prompt"].startswith("Current step: decide_lung_right")
    assert "Distance 1:" in guidance["prompt"] and "at most three sentences" in guidance["prompt"]
    assert "proceed: continue to the next step without an optional check" in controller["prompt"]
    assert _schema_in(controller["prompt"])["properties"]["action"]["enum"] == [
        "zoom_consolidation_right",
        "proceed",
    ]


def test_no_call_is_made_for_the_report(study: SeedStudy) -> None:
    """Spec v0.7.3 W-1: GENERATE_REPORT makes no call; nor does FINAL_CHECK (researcher
    decision 2026-11-19)."""
    stages = [c.node_id for c in study.tracer.calls]

    assert "generate_report" not in stages
    assert "final_check" not in stages


def test_arm_a_s_single_pass_is_the_design_s_free_text_prompt(templates: TemplateSet) -> None:
    engine = FakeEngine(VLM_MODEL, ["Findings."])
    vlm = ModelVLM(engine, templates, _image, VOCAB)

    vlm.describe(
        VLMFreeTextRequest(
            call_id="a",
            template_id=ARM_A_TEMPLATE_ID,
            image_ref="f" * 64,
            decoding=DecodingParams(temperature=0),
        )
    )

    (call,) = engine.calls
    assert call["system"] == "You are an experienced radiologist."
    assert call["prompt"].startswith("Write the Findings section of the radiology report")
    assert call["prompt"].endswith("Write the Findings text only.")


# ---------------------------------------------------------------------------
# the B8 linter (decision 0017 item 8; implementation item c)
# ---------------------------------------------------------------------------

_PLACEHOLDER = re.compile(r"\{[a-z_]+\}")
_LIST_MARKER = re.compile(r"^\s*\d+\.\s")
_PART = re.compile(r"\bPart \d+\b")


def _wording(templates: TemplateSet) -> list[tuple[str, str]]:
    parts = [(f"fragment {name}", text) for name, text in templates.fragments.items()]
    for key, template in templates.templates.items():
        parts += [(f"{key} system", template.system or ""), (f"{key} user", template.user)]
    return parts


def test_the_wording_passes_the_b8_linter(templates: TemplateSet) -> None:
    """Each template's own wording, placeholders removed, line by line; only structural
    numbering ("Part 1", a list marker) is exempt from the numeric-prior rule."""
    active, blocked = lint_terms(VOCAB)
    blockable = lint_blockable_terms(VOCAB)
    problems = []
    for where, text in _wording(templates):
        for line in _PLACEHOLDER.sub("", text).splitlines():
            line = _PART.sub("Part", _LIST_MARKER.sub("", line))
            problems += [
                f"{where}: {p}" for p in lint_text(line, active, blocked, set(), blockable)
            ]

    assert problems == []


def test_no_rendered_prompt_holds_a_blocked_term(reads: dict[str, Read], study: SeedStudy) -> None:
    active, blocked = lint_terms(VOCAB)
    blockable = lint_blockable_terms(VOCAB)
    calls = [call for _, call in _vlm_prompts(reads)] + study.engine.calls
    problems = []
    for call in calls:
        text = (call["system"] or "") + "\n" + call["prompt"]
        problems += [
            p
            for p in lint_text(text, active, blocked, set(), blockable)
            if p.startswith(("finding term", "term "))
        ]

    assert problems == []


def test_no_injected_schema_carries_code_text(reads: dict[str, Read], study: SeedStudy) -> None:
    """Pydantic copies a model's docstring into its schema as a description; none may
    reach a prompt (hard rule 3)."""
    calls = [call for _, call in _vlm_prompts(reads)] + study.engine.calls
    schemas = [_schema_in(c["prompt"]) for c in calls if SCHEMA_INTRO in c["prompt"]]

    assert len(schemas) > len(reads)
    assert all('"description"' not in json.dumps(schema) for schema in schemas)
    # flat: the model echoed a $defs block (decision 0017 amendment 2026-11-12)
    assert all("$defs" not in json.dumps(s) and "$ref" not in json.dumps(s) for s in schemas)


# ---------------------------------------------------------------------------
# entry-ID aliases and the omitted Part 2 (decision 0017 amendment 2026-11-10)
# ---------------------------------------------------------------------------


def test_no_rendered_prompt_holds_a_64_hex_string(reads: dict[str, Read], study: SeedStudy) -> None:
    """No study hash, entry ID or call ID reaches a model. (The verifier prompt, which showed
    entry aliases, is gone: researcher decision 2026-11-23.)"""
    calls = [call for _, call in _vlm_prompts(reads)] + study.engine.calls

    assert calls
    for call in calls:
        assert HEX64.search((call["system"] or "") + call["prompt"]) is None


NO_QUESTIONS = [
    "assess_region:airway_mediastinum",
    "assess_region:devices",
]  # the bones read asks FRACTURE as a question from vocabulary v0.3


@pytest.mark.parametrize("template_id", NO_QUESTIONS)
def test_a_region_that_asks_no_question_has_no_part_2(
    reads: dict[str, Read], template_id: str
) -> None:
    """Its schema still requires the yes/no list, empty; the example reply gives it."""
    region = template_id.removeprefix("assess_region:")
    assert VOCAB.question_set(region).yes_no_concepts == []

    for key in (template_id, template_id + ":strict"):
        prompt = reads[template_id].calls[key]["prompt"]
        assert "Part 1 — Findings." in prompt
        assert "Part 2" not in prompt and "Is there" not in prompt
        assert "\n\n\n" not in prompt
        schema = _schema_in(prompt)
        assert schema["properties"]["yes_no"] == {"type": "array", "maxItems": 0}
        assert "yes_no" in schema["required"]
    assert reads[template_id].ran.outcome is Outcome.OK


def test_a_region_that_asks_questions_keeps_part_2(reads: dict[str, Read]) -> None:
    for template_id in _base_assess_ids():
        covers = assess_node(template_id).covers
        if any(VOCAB.question_set(r).yes_no_concepts for r in covers):
            assert "Part 2 — Questions." in reads[template_id].calls[template_id]["prompt"]


# ---------------------------------------------------------------------------
# after the first smoke test (decision 0017 amendment 2026-11-12)
# ---------------------------------------------------------------------------

EMPTY_FINDINGS_OK = "If you see no abnormalities, an empty findings list is a valid answer."


def test_the_strict_retry_says_an_empty_findings_list_is_valid(reads: dict[str, Read]) -> None:
    """G1: the retry must not push the model towards reporting something."""
    for template_id in _base_assess_ids():
        strict = reads[template_id].calls[template_id + ":strict"]["prompt"]
        assert EMPTY_FINDINGS_OK in strict
        assert EMPTY_FINDINGS_OK not in reads[template_id].calls[template_id]["prompt"]


@pytest.mark.parametrize("template_id", NO_QUESTIONS)
def test_a_reply_without_the_yes_no_list_parses_where_no_question_is_asked(
    templates: TemplateSet, template_id: str
) -> None:
    node = assess_node(template_id)
    reply = region_example(node.covers, node.input)
    del reply["yes_no"]

    read = Read(templates, node, [json.dumps(reply)])

    assert read.ran.outcome is Outcome.OK
    assert list(read.calls) == [template_id]  # no retry
    assert read.ran.failures == []
    assert any(e.source_node == node.id for e in read.ran.state.evidence)


def test_a_reply_without_the_yes_no_list_fails_where_questions_are_asked(
    templates: TemplateSet,
) -> None:
    node = assess_node("assess_region:pleura")
    reply = region_example(node.covers, node.input)
    del reply["yes_no"]

    read = Read(templates, node, [json.dumps(reply)])

    assert read.ran.outcome is Outcome.PARSE_FAIL
    assert list(read.calls) == ["assess_region:pleura", "assess_region:pleura:strict"]


def test_the_final_check_review_template_is_gone() -> None:
    """FINAL_CHECK makes no model call (researcher decision 2026-11-19): no template set or
    manifest has its review, nor the fragment only it used."""
    import yaml

    from tests.conftest import REPO_ROOT

    assert "final_check:F1" not in GRAPH_IDS
    for name in ("templates_v0.1.yaml", "smoke_placeholder.yaml"):
        data = yaml.safe_load(
            (REPO_ROOT / "config" / "templates" / name).read_text(encoding="utf-8")
        )
        assert "final_check:F1" not in data["templates"], name
        assert "numbered_sentence" not in data["fragments"], name


def test_the_verifier_review_templates_are_gone() -> None:
    """VERIFY_EVIDENCE makes no model call (researcher decision 2026-11-23): no template set
    or manifest has the verifier's review."""
    import yaml

    from tests.conftest import REPO_ROOT

    assert not any(t.startswith("verifier:") for t in GRAPH_IDS)
    for name in ("templates_v0.1.yaml", "smoke_placeholder.yaml"):
        data = yaml.safe_load(
            (REPO_ROOT / "config" / "templates" / name).read_text(encoding="utf-8")
        )
        assert not any(str(t).startswith("verifier:") for t in data["templates"]), name


# ---------------------------------------------------------------------------
# V5: V3 with the per-concept checklist and reworded guidance and controller (researcher
# decision 2026-11-23, task 3d O1, O4)
# ---------------------------------------------------------------------------


def _v5() -> TemplateSet:
    return load_template_set(named_template_set("V5", REPO_ROOT / "config" / "templates"))


def test_v5_is_v3_with_the_checklist() -> None:
    v5 = _v5()

    assert v5.status == "draft"
    assert v5.options.region_findings_checklist is True
    assert v5.options.region_description is True
    assert v5.options.region_findings_without_yes_no is True


def test_v5_asks_every_listed_concept_with_not_seen() -> None:
    v5 = _v5()
    for key in ("assess_region:*", "assess_region:*+*", "assess_region:*:crop_*"):
        user = v5.template(key).user
        assert "not_seen" in user, key
        assert "List every abnormality" not in user, key


def test_v5_guidance_names_checks_by_step_id_and_the_controller_ignores_other_actions() -> None:
    v5 = _v5()

    from chestxpg.executor._decide import CONTROLLER_TEMPLATE_ID, GUIDANCE_TEMPLATE_ID

    guidance_template = v5.template(GUIDANCE_TEMPLATE_ID)
    guidance = guidance_template.user + (guidance_template.system or "")
    controller = v5.template(CONTROLLER_TEMPLATE_ID).user
    assert "step ID" in guidance and "leads to directly" in guidance
    assert "not in the list" in controller


def test_v5_wording_passes_the_b8_linter() -> None:
    test_the_wording_passes_the_b8_linter(_v5())


@pytest.mark.integrity
def test_the_set_frozen_at_m3_has_its_pinned_hash() -> None:
    """Decision 0020 amendment 2026-11-25: config/templates/frozen.yaml pins V8 on templates-v0.1
    with the hash the M3 acceptance run recorded; the set's files must keep their bytes."""
    import yaml

    from chestxpg.models import load_template_set

    folder = REPO_ROOT / "config" / "templates"
    pin = yaml.safe_load((folder / "frozen.yaml").read_text(encoding="utf-8"))
    loaded = load_template_set(folder / pin["set"])
    assert pin["frozen_at"] == "M3"
    assert loaded.id == pin["id"]
    assert loaded.sha256 == pin["sha256"]


def test_arm_b_s_wording_passes_the_b8_linter() -> None:
    """Decision 0021: arm B's own templates are linted as arm D's are."""
    from chestxpg.models import load_template_set

    b_set = load_template_set(REPO_ROOT / "config" / "templates" / "arm_b_v1.yaml")
    active, blocked = lint_terms(VOCAB)
    blockable = lint_blockable_terms(VOCAB)
    problems = []
    for key, template in b_set.templates.items():
        if not key.startswith(ARM_B_PREFIX):
            continue
        for where, text in (
            (f"{key} system", template.system or ""),
            (f"{key} user", template.user),
        ):
            for line in _PLACEHOLDER.sub("", text).splitlines():
                line = _PART.sub("Part", _LIST_MARKER.sub("", line))
                problems += [
                    f"{where}: {p}" for p in lint_text(line, active, blocked, set(), blockable)
                ]
    assert problems == []


@pytest.mark.integrity
def test_arm_b_s_frozen_set_has_its_pinned_hash() -> None:
    """Decision 0021 amendment 2026-11-25: frozen_arm_b.yaml pins arm B's round-2 set."""
    import yaml

    from chestxpg.models import load_template_set

    folder = REPO_ROOT / "config" / "templates"
    pin = yaml.safe_load((folder / "frozen_arm_b.yaml").read_text(encoding="utf-8"))
    loaded = load_template_set(folder / pin["set"])
    assert pin["frozen_at"] == "M4"
    assert (loaded.id, loaded.sha256) == (pin["id"], pin["sha256"])


def test_the_refiner_s_wording_passes_the_b8_linter() -> None:
    """Decision 0024: the refiner's template is linted as the arms' are."""
    from chestxpg.models import load_template_set

    refiner = load_template_set(REPO_ROOT / "config" / "templates" / "refiner_v1.yaml")
    active, blocked = lint_terms(VOCAB)
    blockable = lint_blockable_terms(VOCAB)
    problems = []
    for key, template in refiner.templates.items():
        for where, text in (
            (f"{key} system", template.system or ""),
            (f"{key} user", template.user),
        ):
            for line in _PLACEHOLDER.sub("", text).splitlines():
                line = _PART.sub("Part", _LIST_MARKER.sub("", line))
                problems += [
                    f"{where}: {p}" for p in lint_text(line, active, blocked, set(), blockable)
                ]
    assert problems == []
