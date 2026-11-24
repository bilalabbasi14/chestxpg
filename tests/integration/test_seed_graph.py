"""The seed graph `seed-v0-draft` (decision 0012): structure, validation on the real
vocabulary and the template manifest, B5 worst case and reserve, registration, rendering,
and end-to-end studies on scripted backends checked against the M3 criteria (spec §3.4,
§4.4, §14 M3)."""

import importlib.util
import re
from functools import cache
from types import ModuleType
from typing import Any

import pytest

from chestxpg.backends.scripted import (
    UNPARSABLE,
    ScriptedClassifier,
    ScriptedController,
    ScriptedGuidance,
    ScriptedTextLLM,
    ScriptedVLM,
)
from chestxpg.enums import Arm, Assertion, Split
from chestxpg.executor import StudyInput, execute, reserve_at_start
from chestxpg.executor._attempt import initial_state
from chestxpg.executor._graph import GraphView
from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    RunnerConfig,
    load_classifier_table,
    standard_runners,
)
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph, NodeType
from chestxpg.graph.io import canonical_json
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry, GraphStatus
from chestxpg.state import SentenceKind, State, SupportSource
from chestxpg.tracing import StepKind
from chestxpg.validation import (
    DEFAULT_TEMPLATE_MANIFEST,
    CheckId,
    ValidationResult,
    load_template_ids,
    validate,
)
from chestxpg.viz import render
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.tracer import StepRecordingTracer, assert_replays
from tests.integration.test_pipeline_e2e import QUALITY, assert_m3, f, yn

pytestmark = pytest.mark.integrity

BUILDER = REPO_ROOT / "scripts" / "build_seed_graph.py"
GRAPH_ID = "seed-v0-draft"
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
TEMPLATES = load_template_ids(REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST)
# the concepts the classifier table maps to: B9 checks SECOND_READ targets (decision 0019)
CLASSIFIER = frozenset(
    row.concept
    for row in load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, VOCAB).values()
)
TEST_CAP = 28  # an integer stand-in for the P0 cap: the B5 worst case
C = CheckId


@cache
def builder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_seed_graph", BUILDER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def seed() -> Graph:
    graph: Graph = builder().build()
    return graph


def with_cap(graph: Graph, cap: int, reserved: int | str | None = None) -> Graph:
    update: dict[str, Any] = {"max_calls": cap}
    if reserved is not None:
        update["reserved_for_guaranteed"] = reserved
    return graph.model_copy(update={"budget": graph.budget.model_copy(update=update)})


def failures(result: ValidationResult) -> list[tuple[str, str]]:
    return [(x.check.value, x.message) for x in result.failed]


# ---------------------------------------------------------------------------
# structure (decision 0012)
# ---------------------------------------------------------------------------


def _out(graph: Graph, source: str, relation: str) -> list[str]:
    return [e.target for e in graph.edges if e.source == source and e.relation == relation]


def test_seed_structure_follows_decision_0012() -> None:
    graph = seed()
    by_type: dict[NodeType, list[str]] = {}
    for node in graph.nodes:
        by_type.setdefault(node.type, []).append(node.id)

    assert graph.graph_id == GRAPH_ID and graph.parent_id is None
    assert graph.vocabulary_sha256 is None  # D13: recorded at freezing
    assert graph.budget.max_calls == "<set from P0>"
    assert graph.coverage_list == VOCAB.region_ids()  # D1: the spec coverage-list order
    assert len(graph.nodes) == 30
    assert len(by_type[NodeType.ASSESS_REGION]) == len(by_type[NodeType.DECIDE]) == 7
    assert len(by_type[NodeType.RECORD]) == 1
    assert len(by_type[NodeType.ZOOM]) == 8 and by_type[NodeType.SECOND_READ] == [
        "second_read_heart"
    ]
    assert NodeType.PROBE not in by_type  # D7
    assert all(
        n.input == "full_image" for n in graph.nodes if n.type is NodeType.ASSESS_REGION
    )  # D4
    variants = {n.type: getattr(n, "variant", None) for n in graph.nodes}
    assert variants[NodeType.VERIFY_EVIDENCE].startswith("V1")  # D8
    assert variants[NodeType.FINAL_CHECK].startswith("F1")
    assert _out(graph, "assess_pleura", "TRIGGERS") == [
        "zoom_effusion_left",
        "zoom_effusion_right",
        "zoom_pneumothorax_left",
        "zoom_pneumothorax_right",
    ]
    assert _out(graph, "decide_lung_right", "OPTION") == [
        "zoom_consolidation_right",
        "zoom_lesion_right",
    ]
    assert _out(graph, "decide_lung_left", "OPTION") == [
        "zoom_consolidation_left",
        "zoom_lesion_left",
    ]
    assert _out(graph, "decide_heart", "OPTION") == ["second_read_heart"]
    assert _out(graph, "decide_devices", "NEXT") == ["record"]


# ---------------------------------------------------------------------------
# validation, B5 and the reserve
# ---------------------------------------------------------------------------


def test_seed_fails_only_b5_on_the_placeholder_cap() -> None:
    result = validate(seed(), VOCAB, TEMPLATES, classifier_concepts=CLASSIFIER)

    assert failures(result) == [
        ("B5", "call cap is the placeholder '<set from P0>' (worst case 28 calls)")
    ]
    assert result.skipped == []


def test_seed_edge_text_passes_b8_and_b9() -> None:
    graph = seed()
    result = validate(graph, VOCAB, TEMPLATES, classifier_concepts=CLASSIFIER)

    assert all(e.guidance and e.pitfalls for e in graph.edges if e.relation != "NEXT")
    assert {C.B8, C.B9}.isdisjoint({x.check for x in result.failed})


def test_seed_is_built_against_vocabulary_v1_0() -> None:
    graph = seed()

    assert graph.vocabulary_version == VOCAB.version == "1.0.0"


def test_seed_reserve_at_start_is_14() -> None:
    """Spec v0.7.3 §2.3 (C.6 statement 3): 7 region reads of 2 calls; the verifier,
    GENERATE_REPORT and FINAL_CHECK 0 (no model call, researcher decisions 2026-11-19 and
    2026-11-23)."""
    view = GraphView.build(seed(), VOCAB)

    assert view.reserve["start"] == 7 * 2 + 0 + 0 + 0 == 14


def test_seed_records_its_reserve_at_start() -> None:
    """V7-13: the builder writes the reserve at START, a reviewable number in the graph."""
    graph = seed()

    assert graph.budget.reserved_for_guaranteed == reserve_at_start(graph, VOCAB) == 14
    wrong = validate(
        with_cap(graph, 28, reserved=13), VOCAB, TEMPLATES, classifier_concepts=CLASSIFIER
    )
    assert failures(wrong) == [
        ("B5", "reserved_for_guaranteed is 13; the reserve at START is 14 calls")
    ]


# ---------------------------------------------------------------------------
# registration and rendering
# ---------------------------------------------------------------------------


def test_registered_seed_equals_the_builder_output() -> None:
    registry = GraphRegistry(REPO_ROOT / DEFAULT_REGISTRY_DIR)
    entry = registry.entry(GRAPH_ID)

    assert (REPO_ROOT / DEFAULT_REGISTRY_DIR / f"{GRAPH_ID}.json").read_bytes() == canonical_json(
        seed()
    )
    assert entry.status is GraphStatus.DRAFT
    assert entry.vocabulary_sha256 is None
    assert registry.verify(GRAPH_ID)


def test_seed_renders_without_problems() -> None:
    markdown = render(seed(), "markdown")

    assert "## Problems" not in markdown
    assert "second&#95;read&#95;heart" in markdown or "second_read_heart" in markdown


# ---------------------------------------------------------------------------
# end-to-end studies (real vocabulary, scripted backends, integer test cap)
# ---------------------------------------------------------------------------

NORMAL: dict[str, Any] = {
    region: {"findings": [], "yes_no": [yn(region, c) for c in qs.yes_no_concepts]}
    for region in VOCAB.region_ids()
    for qs in [VOCAB.question_set(region)]
}
OPTIONAL = {NodeType.ZOOM, NodeType.SECOND_READ, NodeType.PROBE}


SEED_INPUT = StudyInput(study_id="seed-study", split=Split.DEV, arm=Arm.D, image_ref="img")


class SeedStudy:
    """One study through the seed: per-region replies, per-template zoom replies, scripted
    guidance and controller, classifier probabilities by label."""

    def __init__(
        self,
        reads: dict[str, Any] | None = None,
        zooms: dict[str, Any] | None = None,
        guidance: tuple[str, ...] = ("Suggested action: none",),
        controller: tuple[str | None, ...] = ("proceed",),
        probabilities: dict[str, float] | None = None,
    ) -> None:
        scripts: dict[str, list[Any]] = {"quality_v1": [QUALITY]}
        for region, read in {**NORMAL, **(reads or {})}.items():
            scripts[f"assess_region:{region}"] = [read]
        for template, reply in (zooms or {}).items():
            scripts[template] = [reply]
        self.vlm = ScriptedVLM(scripts)
        self.guidance = ScriptedGuidance(list(guidance))
        self.controller = ScriptedController(list(controller))
        self.classifier = ScriptedClassifier(probabilities)
        self.text_llm = ScriptedTextLLM()  # the verifier's and final check's reviews
        self.tracer = StepRecordingTracer()
        table = load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, VOCAB)
        self.graph = seed()
        self.state: State = execute(
            with_cap(self.graph, TEST_CAP, reserved=14),
            SEED_INPUT,
            vocabulary=VOCAB,
            backends=make_backends(
                self.guidance,
                self.controller,
                vlm=self.vlm,
                text_llm=self.text_llm,
                classifier=self.classifier,
            ),
            tracer=self.tracer,
            runners=standard_runners(VOCAB, RunnerConfig(classifier_table=table)),
        )
        assert_m3(self.state, VOCAB)
        assert_replays(self.tracer.steps, self.tracer.studies)

    @property
    def optional_path(self) -> list[str]:
        types = {n.id: n.type for n in self.graph.nodes}
        return [s.node_id for s in self.state.path if types[s.node_id] in OPTIONAL]

    @property
    def crops(self) -> list[str | None]:
        return [r.crop for r in self.vlm.requests if r.template_id.startswith("zoom:")]

    @property
    def offered(self) -> list[tuple[str, list[str]]]:
        return [
            (d.decision_node, d.admissible) for d in self.tracer.decisions if len(d.admissible) > 1
        ]

    def sentence_kinds(self) -> set[SentenceKind]:
        assert self.state.report is not None
        return {s.kind for s in self.state.report.sentences}


def test_normal_study_has_only_pertinent_negatives_and_no_guidance() -> None:
    study = SeedStudy()

    assert study.sentence_kinds() == {SentenceKind.NEGATIVE}
    assert study.optional_path == [] and study.offered == []
    assert study.guidance.contexts == [] and study.controller.calls == []
    assert study.state.failures == []


def test_region_read_whose_retry_raises_traces_both_calls() -> None:
    """§4.2 (B2.4): the heart read's first, unparsable call and its stricter retry, whose
    backend raises (logged with status error), are traced and counted; both attempts fail
    the same way."""
    scripts: dict[str, list[Any]] = {"quality_v1": [QUALITY]}
    scripts |= {f"assess_region:{region}": [read] for region, read in NORMAL.items()}
    scripts["assess_region:heart"] = [UNPARSABLE]
    scripts["assess_region:heart:strict"] = [RuntimeError("backend down")]
    vlm = ScriptedVLM(scripts)
    tracer = StepRecordingTracer()
    table = load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, VOCAB)
    state = execute(
        with_cap(seed(), TEST_CAP, reserved=14),
        SEED_INPUT,
        vocabulary=VOCAB,
        backends=make_backends(vlm=vlm),
        tracer=tracer,
        runners=standard_runners(VOCAB, RunnerConfig(classifier_table=table)),
    )
    heart = [c for c in tracer.calls if c.node_id == "assess_heart"]

    assert [f.code.value for f in state.failures] == ["system_fail", "system_fail"]
    assert [(c.attempt, c.template_id, c.status.value) for c in heart] == [
        (1, "assess_region:heart", "parse_fail"),
        (1, "assess_region:heart:strict", "error"),
        (2, "assess_region:heart", "parse_fail"),
        (2, "assess_region:heart:strict", "error"),
    ]
    (study,) = tracer.studies
    assert study.totals.calls == len(tracer.calls) == len(vlm.requests)  # every request
    assert state.budget.calls_used == len([c for c in tracer.calls if c.attempt == 2])
    assert_replays(tracer.steps, tracer.studies)


def test_cross_region_side_inconsistency_keeps_the_report_and_logs_its_check() -> None:
    """CC-3, spec v0.7.3 §2.2: pneumothorax right from the right lung and bilateral from the
    pleura. The rendered report is kept; its rule (b) failure is recorded and logged as
    `final_check_failed`, not hidden."""
    study = SeedStudy(
        reads={
            "lung_right": {
                "findings": [f("lung_right", "PNEUMOTHORAX", side="right")],
                "yes_no": [
                    yn("lung_right", "CONSOLIDATION"),
                    yn("lung_right", "PNEUMOTHORAX", "present_definite"),
                ],
            },
            "pleura": {
                "findings": [f("pleura", "PNEUMOTHORAX", side="bilateral")],
                "yes_no": [
                    yn("pleura", "PLEURAL_EFFUSION"),
                    yn("pleura", "PNEUMOTHORAX", "present_definite"),
                ],
            },
        }
    )
    report = study.state.report
    assert report is not None

    assert "There is right pneumothorax. There is bilateral pneumothorax." in report.text
    assert [(x.code.value, x.detail) for x in study.state.failures] == [
        ("final_check_failed", "contradiction"),
    ]
    assert report.version == 1 and len(study.state.report_versions) == 1
    assert report.final_check.contradiction is False
    assert report.final_check.traceability is True


def test_indeterminate_left_effusion_fires_only_the_left_effusion_zoom() -> None:
    study = SeedStudy(
        reads={
            "pleura": {
                "findings": [f("pleura", "PLEURAL_EFFUSION", "indeterminate", side="left")],
                "yes_no": [yn("pleura", "PNEUMOTHORAX")],
            }
        },
        zooms={"zoom:PLEURAL_EFFUSION": {"assertion": "present_definite", "side": "left"}},
    )

    assert study.optional_path == ["zoom_effusion_left"]
    assert study.crops == ["crop:left"]
    assert study.guidance.contexts == []  # triggered, not advised
    (effusion,) = [e for e in study.state.evidence if e.concept == "PLEURAL_EFFUSION"]
    assert [s.source for s in effusion.support] == [SupportSource.VLM_CROP]


def test_indeterminate_pneumothorax_without_side_fires_both_pneumothorax_zooms() -> None:
    study = SeedStudy(
        reads={
            "pleura": {
                "findings": [f("pleura", "PNEUMOTHORAX", "indeterminate")],
                "yes_no": [
                    yn("pleura", "PLEURAL_EFFUSION"),
                    yn("pleura", "PNEUMOTHORAX", "indeterminate"),
                ],
            }
        },
        zooms={"zoom:PNEUMOTHORAX": {"assertion": "absent"}},
    )

    assert study.optional_path == ["zoom_pneumothorax_left", "zoom_pneumothorax_right"]
    assert study.crops == ["crop:left", "crop:right"]
    assert study.guidance.contexts == []


def test_indeterminate_right_consolidation_is_advised_and_zoomed() -> None:
    study = SeedStudy(
        reads={
            "lung_right": {
                "findings": [f("lung_right", "CONSOLIDATION", "indeterminate", side="right")],
                "yes_no": [
                    yn("lung_right", "CONSOLIDATION", "indeterminate"),
                    yn("lung_right", "PNEUMOTHORAX"),
                ],
            }
        },
        zooms={"zoom:CONSOLIDATION": {"assertion": "present_definite", "side": "right"}},
        guidance=("Re-read on the crop.\nSuggested action: zoom_consolidation_right",),
        controller=("zoom_consolidation_right",),
    )

    assert len(study.guidance.contexts) == 1 and len(study.controller.calls) == 1
    assert study.offered == [("decide_lung_right", ["zoom_consolidation_right", "proceed"])]
    (decision,) = [d for d in study.tracer.decisions if d.decision_node == "decide_lung_right"]
    assert decision.suggested_action == decision.chosen_action == "zoom_consolidation_right"
    assert decision.adherence is True
    assert study.optional_path == ["zoom_consolidation_right"]
    assert study.crops == ["crop:right"]


def test_probable_cardiomegaly_is_offered_and_gets_the_classifier_second_read() -> None:
    study = SeedStudy(
        reads={
            "heart": {
                "findings": [f("heart", "CARDIOMEGALY", "present_probable")],
                "yes_no": [yn("heart", "CARDIOMEGALY", "present_probable")],
            }
        },
        guidance=("Suggested action: second_read_heart",),
        controller=("second_read_heart",),
        probabilities={"Cardiomegaly": 0.8},
    )

    assert study.offered == [("decide_heart", ["second_read_heart", "proceed"])]
    assert study.optional_path == ["second_read_heart"]
    assert len(study.classifier.requests) == 1
    cardiomegaly = [e for e in study.state.evidence if e.concept == "CARDIOMEGALY"]
    assert cardiomegaly and all(
        e.assertion is Assertion.PRESENT_PROBABLE
        and [(s.source, s.agrees) for s in e.support] == [(SupportSource.CLASSIFIER, True)]
        for e in cardiomegaly
    )


def test_overlay_follows_consecutive_triggered_side_trips() -> None:
    """Both pneumothorax zooms fire: the path runs zoom_left -> zoom_right, which is the
    second side trip from assess_pleura (decisions 0007, 0009 amendment), not an edge."""
    study = SeedStudy(
        reads={
            "pleura": {
                "findings": [f("pleura", "PNEUMOTHORAX", "indeterminate")],
                "yes_no": [
                    yn("pleura", "PLEURAL_EFFUSION"),
                    yn("pleura", "PNEUMOTHORAX", "indeterminate"),
                ],
            }
        },
        zooms={"zoom:PNEUMOTHORAX": {"assertion": "absent"}},
    )
    (record,) = study.tracer.studies
    markdown = render(study.graph, "markdown", trace=record, trace_calls=study.tracer.calls)

    assert "## Trace problems" not in markdown
    edges = list(study.graph.edges)
    links = re.search(r"^    linkStyle ([\d,]+) ", markdown, re.M)
    assert links is not None
    highlighted = {(edges[int(i)].source, edges[int(i)].target) for i in links[1].split(",")}
    assert {
        ("assess_pleura", "zoom_pneumothorax_left"),
        ("assess_pleura", "zoom_pneumothorax_right"),
        ("zoom_pneumothorax_right", "decide_pleura"),
    } <= highlighted
    assert ("zoom_pneumothorax_left", "decide_pleura") not in highlighted


def test_logged_initial_state_is_the_executors_for_the_seed() -> None:
    """Decision 0013: replay starts from the logged initial state, never a rebuilt one."""
    study = SeedStudy()
    (start,) = [s for s in study.tracer.steps if s.kind is StepKind.STUDY_START]
    view = GraphView.build(with_cap(study.graph, TEST_CAP, reserved=14), VOCAB)

    assert start.initial_state == initial_state(view, SEED_INPUT)


# ---------------------------------------------------------------------------
# SECOND_READ target concepts (decision 0019)
# ---------------------------------------------------------------------------


def test_the_heart_second_read_targets_cardiomegaly_only() -> None:
    """Decision 0012 D6: re-examine the heart for cardiomegaly. It keeps V7-17 as stated
    (v0.7.1 CC-5): the classifier reads no other concept at this node."""
    (node,) = [n for n in seed().nodes if n.id == "second_read_heart"]

    assert node.concepts == ["CARDIOMEGALY"]


def test_seed_with_the_classifier_table_fails_only_b5_on_the_placeholder_cap() -> None:
    from chestxpg.executor.runners import DEFAULT_CLASSIFIER_TABLE, load_classifier_table

    table = load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, VOCAB)
    concepts = {row.concept for row in table.values()}
    result = validate(seed(), VOCAB, TEMPLATES, classifier_concepts=concepts)

    assert [f.check for f in result.failed] == [C.B5]
    assert result.skipped == []


# ---------------------------------------------------------------------------
# no model call at VERIFY_EVIDENCE (researcher decision 2026-11-23)
# ---------------------------------------------------------------------------


def test_seed_worst_case_is_28_calls_and_its_reserve_14() -> None:
    """29 and 15 before, less the verifier's review."""
    from chestxpg.validation._rules import FIXED_CALLS

    assert FIXED_CALLS[NodeType.VERIFY_EVIDENCE] == 0
    graph = seed()
    assert graph.budget.reserved_for_guaranteed == reserve_at_start(graph, VOCAB) == 14
    clean = validate(with_cap(graph, 28), VOCAB, TEMPLATES, classifier_concepts=CLASSIFIER)
    assert clean.ok, failures(clean)
    over = validate(with_cap(graph, 27), VOCAB, TEMPLATES, classifier_concepts=CLASSIFIER)
    assert failures(over) == [("B5", "worst-case path needs 28 calls; cap is 27")]


# ---- seed-v1: the seed frozen at M3 (decision 0012 amendment 2026-11-24) ---------------------

FROZEN_ID = "seed-v1"


def frozen() -> Graph:
    graph: Graph = builder().build_frozen()
    return graph


def test_seed_v1_is_the_draft_with_its_identity_cap_and_vocabulary_hash() -> None:
    draft, final = seed(), frozen()
    assert final.graph_id == FROZEN_ID
    assert final.parent_id == GRAPH_ID
    assert final.vocabulary_sha256 == VOCAB.sha256
    assert final.vocabulary_version == VOCAB.version == "1.0.0"
    assert final.budget.max_calls == 29
    assert final.budget.reserved_for_guaranteed == draft.budget.reserved_for_guaranteed == 14
    same = {"graph_id", "parent_id", "vocabulary_sha256", "budget"}
    for field in type(final).model_fields:
        if field not in same:
            assert getattr(final, field) == getattr(draft, field), field


def test_seed_v1_passes_every_check_with_the_vocabulary_hash_required() -> None:
    result = validate(
        frozen(), VOCAB, TEMPLATES, require_vocabulary_hash=True, classifier_concepts=CLASSIFIER
    )
    assert result.ok, result.failed
    assert not result.skipped


def test_seed_v1_is_registered_frozen_as_the_drafts_child() -> None:
    registry = GraphRegistry(REPO_ROOT / DEFAULT_REGISTRY_DIR)
    entry = registry.entry(FROZEN_ID)
    assert entry.status is GraphStatus.FROZEN
    assert entry.parent_id == GRAPH_ID
    assert registry.verify(FROZEN_ID)
    assert registry.lineage(FROZEN_ID) == [FROZEN_ID, GRAPH_ID]
    assert canonical_json(registry.get(FROZEN_ID)) == canonical_json(frozen())
    assert registry.entry(GRAPH_ID).status is GraphStatus.DRAFT


def test_freezing_seed_v1_again_is_a_no_op(tmp_path: Any) -> None:
    first = builder().register_frozen(tmp_path)
    again = builder().register_frozen(tmp_path)
    assert first == again
    assert first.status is GraphStatus.FROZEN
