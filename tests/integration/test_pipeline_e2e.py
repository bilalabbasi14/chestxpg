"""End-to-end studies through execute() with the standard runners on scripted backends
(spec §14 M3; decisions 0007, 0010).

The graph is the 0009 backbone plus one RECORD before the verifier (the §4.4 backbone
records after reading; the bilateral merge needs it), checked with validate(). Concepts of
the validator fixture vocabulary stand in for clinical ones: AIR_LEAK (asked by both lungs
and the pleura, a pertinent negative) for pneumothorax, LUNG_SPOT (both lungs, not
pertinent) for edema.

For every study the M3 criteria hold: every region assessed or not_assessed, each
not_assessed region has its limitation sentence, every sentence traced, no unsupported
negative, no "no finding".
"""

import itertools
import json
from collections.abc import Callable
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
from chestxpg.enums import Arm, RegionStatus, Split
from chestxpg.executor import ExecutorConfig, NodeRunners, StudyInput, execute
from chestxpg.executor.runners import plan_report, standard_runners
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph
from chestxpg.state import SentenceKind, State, StudyNormal, SupportSource, stateable_negatives
from chestxpg.tracing import Tracer
from chestxpg.validation import validate
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR
from tests.fakes.tracer import StepRecordingTracer, assert_replays

pytestmark = pytest.mark.integrity

VOCAB = load_vocabulary(FIXTURES_DIR / "vocab" / "validator.yaml")
TEMPLATES = frozenset(
    (FIXTURES_DIR / "graphs" / "templates.txt").read_text(encoding="utf-8").split()
)


def _graph(cap: int | None = None) -> Graph:
    data: dict[str, Any] = json.loads(
        (FIXTURES_DIR / "graphs" / "valid" / "backbone.json").read_text(encoding="utf-8")
    )
    data["nodes"].append({"id": "record", "type": "RECORD"})
    for edge in data["edges"]:
        if (edge["source"], edge["target"]) == ("decide_heart", "verify"):
            edge["target"] = "record"
    data["edges"].append({"source": "record", "target": "verify", "relation": "NEXT"})
    if cap is not None:
        data["budget"]["max_calls"] = cap
    return Graph.model_validate(data)


def test_the_end_to_end_graph_is_valid() -> None:
    result = validate(_graph(), VOCAB, TEMPLATES, require_vocabulary_hash=True)
    assert result.ok, [(f.check.value, f.message) for f in result.failed]


# ---------------------------------------------------------------------------
# scripted studies
# ---------------------------------------------------------------------------

QUALITY = {
    "projection": "PA",
    "rotation": "none",
    "inspiration": "adequate",
    "penetration": "adequate",
    "flags": [],
}


def f(
    region: str,
    concept: str,
    assertion: str = "present_definite",
    side: str = "n/a",
    zone: str = "n/a",
) -> dict:
    return {
        "region": region,
        "concept": concept,
        "assertion": assertion,
        "side": side,
        "zone": zone,
        "severity": "n/a",
    }


def yn(region: str, concept: str, answer: str = "absent") -> dict:
    return {"region": region, "concept": concept, "answer": answer}


NORMAL: dict[str, Any] = {
    "lung_right": {"findings": [], "yes_no": [yn("lung_right", "AIR_LEAK")]},
    "lung_left": {"findings": [], "yes_no": [yn("lung_left", "AIR_LEAK")]},
    "pleura": {"findings": [], "yes_no": [yn("pleura", "PLEURAL_FLUID"), yn("pleura", "AIR_LEAK")]},
    "heart": {"findings": [], "yes_no": [yn("heart", "BIG_HEART")]},
}


def ticking() -> Callable[[], float]:
    """A deterministic executor clock: one second per reading."""
    ticks = itertools.count()
    return lambda: float(next(ticks))


class Study:
    """One study: per region a reply (or a list, one per call incl. the strict retry)."""

    def __init__(
        self,
        cap: int | None = None,
        zoom: list | None = None,
        runners: NodeRunners | None = None,
        tracer: Tracer | None = None,
        study_id: str = "study",
        check_m3: bool = True,
        **reads: Any,
    ) -> None:
        scripts: dict[str, list] = {"quality_v1": [QUALITY]}
        for region, read in {**NORMAL, **reads}.items():
            calls = read if isinstance(read, list) else [read]
            scripts[f"assess_region:{region}"] = calls[:1]
            scripts[f"assess_region:{region}:strict"] = calls[1:] or calls[:1]
        if zoom is not None:
            scripts["zoom:AIR_LEAK"] = zoom
        self.vlm = ScriptedVLM(scripts)
        self.text_llm = ScriptedTextLLM()  # unused: no node calls a text model (2026-11-23)
        self.tracer: Tracer = tracer if tracer is not None else StepRecordingTracer()
        self.state: State = execute(
            _graph(cap),
            StudyInput(study_id=study_id, split=Split.DEV, arm=Arm.D, image_ref="img"),
            vocabulary=VOCAB,
            backends=make_backends(
                ScriptedGuidance(["Suggested action: none"]),
                ScriptedController(["proceed"]),
                vlm=self.vlm,
                text_llm=self.text_llm,
                classifier=ScriptedClassifier(),
            ),
            tracer=self.tracer,
            runners=runners,  # None: execute()'s standard runners
            config=ExecutorConfig(clock=ticking()),  # deterministic wall-clock time
        )
        if check_m3:  # off only where the budget runs out before a region is read
            assert_m3(self.state)
        if isinstance(self.tracer, StepRecordingTracer):
            assert_replays(self.tracer.steps, self.tracer.studies)

    @property
    def texts(self) -> list[str]:
        assert self.state.report is not None
        return [s.text for s in self.state.report.sentences]

    @property
    def codes(self) -> list[str]:
        return [x.code.value for x in self.state.failures]

    def sentence(self, text: str) -> Any:
        assert self.state.report is not None
        (found,) = [s for s in self.state.report.sentences if s.text == text]
        return found


def assert_m3(state: State, vocab: Vocabulary = VOCAB) -> None:
    """§14 M3: coverage, limitation sentences, traceability, negative provenance, R5."""
    report = state.report
    assert report is not None
    for region in vocab.region_ids():
        assert state.regions[region].status in (RegionStatus.ASSESSED, RegionStatus.NOT_ASSESSED)
    limitations = {s.region: s.text for s in report.sentences if s.kind is SentenceKind.LIMITATION}
    for region, rs in state.regions.items():
        if rs.status is RegionStatus.NOT_ASSESSED:
            assert limitations.get(region) == vocab.limitation_sentence(region), region
    ids = {e.entry_id for e in state.evidence}
    for sentence in report.sentences:
        if sentence.kind is SentenceKind.LIMITATION:
            assert state.regions[sentence.region or ""].status is RegionStatus.NOT_ASSESSED
        else:
            assert sentence.entry_ids and set(sentence.entry_ids) <= ids, sentence
    stateable = {n.concept: set(n.entry_ids) for n in stateable_negatives(state, vocab)}
    for sentence in report.sentences:
        if sentence.kind is SentenceKind.NEGATIVE:
            (concept,) = {e.concept for e in state.evidence if e.entry_id in sentence.entry_ids}
            assert concept in stateable and set(sentence.entry_ids) <= stateable[concept]
    assert "no finding" not in report.text.lower()


NEGATIVES = ["No air leak.", "No pleural fluid.", "No big heart."]


def test_normal_study() -> None:
    study = Study()

    assert study.texts == NEGATIVES
    assert study.state.derived.study_normal is StudyNormal.TRUE
    assert study.codes == []


def test_right_pneumothorax_written_once_from_lung_and_pleura() -> None:
    study = Study(
        lung_right={
            "findings": [f("lung_right", "AIR_LEAK", side="right")],
            "yes_no": [yn("lung_right", "AIR_LEAK", "present_definite")],
        },
        pleura={
            "findings": [f("pleura", "AIR_LEAK", side="right")],
            "yes_no": [yn("pleura", "PLEURAL_FLUID"), yn("pleura", "AIR_LEAK", "present_definite")],
        },
    )

    assert study.texts == ["There is right air leak.", "No pleural fluid.", "No big heart."]
    cited = study.sentence("There is right air leak.").entry_ids
    assert {e.region for e in study.state.evidence if e.entry_id in cited} == {
        "lung_right",
        "pleura",
    }
    assert study.state.derived.study_normal is StudyNormal.FALSE


def test_bilateral_finding_is_merged() -> None:
    study = Study(
        lung_right={
            "findings": [f("lung_right", "LUNG_SPOT", side="right")],
            "yes_no": [yn("lung_right", "AIR_LEAK")],
        },
        lung_left={
            "findings": [f("lung_left", "LUNG_SPOT", side="left")],
            "yes_no": [yn("lung_left", "AIR_LEAK")],
        },
    )

    assert study.texts == ["There is bilateral lung spot.", *NEGATIVES]
    (merged_id,) = study.sentence("There is bilateral lung spot.").entry_ids
    merged = next(e for e in study.state.evidence if e.entry_id == merged_id)
    assert len(merged.derived_from) == 2


def test_region_parse_failure_gives_a_limitation_sentence() -> None:
    study = Study(heart=[UNPARSABLE, UNPARSABLE])

    assert study.state.regions["heart"].status is RegionStatus.NOT_ASSESSED
    assert study.texts == [
        "No air leak.",
        "No pleural fluid.",
        "The heart is not adequately assessed.",
    ]
    assert study.state.derived.study_normal is StudyNormal.UNDETERMINED
    assert study.codes == ["parse_fail"]


def test_empty_reply_with_yes_no_questions_is_refused() -> None:
    empty: dict[str, Any] = {"findings": [], "yes_no": []}
    study = Study(pleura=[empty, empty])

    assert study.state.regions["pleura"].status is RegionStatus.NOT_ASSESSED
    assert "The pleural spaces are not adequately assessed." in study.texts
    assert "No air leak." not in study.texts  # the pleura also asks it, unanswered
    assert study.codes == ["refused"]


def test_out_of_schema_concepts() -> None:
    study = Study(
        lung_left={
            "findings": [
                f("lung_left", "free air", side="left"),  # synonym
                f("lung_left", "small calcified granuloma", side="left"),  # OTHER
                f("lung_left", "a 30% density", side="left"),
            ],  # dropped
            "yes_no": [yn("lung_left", "AIR_LEAK", "present_definite")],
        }
    )

    assert "There is left air leak." in study.texts
    assert "There is left small calcified granuloma." in study.texts
    assert study.codes == ["concept_unmapped"]


def test_zoom_support_on_an_indeterminate_entry() -> None:
    study = Study(
        lung_right={
            "findings": [f("lung_right", "AIR_LEAK", "indeterminate", side="right")],
            "yes_no": [yn("lung_right", "AIR_LEAK", "indeterminate")],
        },
        zoom=[{"assertion": "present_definite", "side": "right"}],
    )

    assert "zoom_lung_right" in [s.node_id for s in study.state.path]
    supported = [
        e for e in study.state.evidence if e.concept == "AIR_LEAK" and e.region == "lung_right"
    ]
    assert supported and all(
        any(s.source is SupportSource.VLM_CROP for s in e.support) for e in supported
    )
    assert "Possible right air leak." in study.texts  # V1: a disagreeing read hedges
    assert "No air leak." not in study.texts


def test_the_report_is_rendered_and_checked_in_code() -> None:
    """Spec v0.7.3 W-1 (C.6 statements 1 and 2): GENERATE_REPORT makes no model call and its
    report is `plan_report` in the fixed section order; FINAL_CHECK and the verifier make no
    model call either (researcher decisions 2026-11-19 and 2026-11-23); the report is kept."""
    tracer = StepRecordingTracer()
    left = {
        "findings": [f("lung_left", "LUNG_SPOT", side="left")],
        "yes_no": [yn("lung_left", "AIR_LEAK")],
    }
    study = Study(tracer=tracer, lung_left=left)
    report = study.state.report
    assert report is not None

    assert [c.node_id for c in tracer.calls if c.node_id in ("generate", "final")] == []
    assert study.text_llm.requests == []  # no node calls a text model (2026-11-23)
    assert report.sentences == plan_report(study.state, VOCAB)
    assert report.source == "writer" and report.version == 1
    assert study.state.report_versions == [report]
    assert study.state.failures == []


def test_budget_exhaustion_uses_the_forced_template() -> None:
    """Exhaustion needs a cap below the B5 worst case, so this graph would not pass B5.
    After the region reads no guaranteed node costs a call (the verifier, GENERATE_REPORT and
    FINAL_CHECK make none: spec v0.7.3 W-1; researcher decisions 2026-11-19 and 2026-11-23),
    so the budget can only run out at a read. With five calls the heart read (worst case 2)
    is not reached: the code template is written from the evidence so far, and its check
    records the unread region as a coverage failure (spec v0.8 §5.2)."""
    study = Study(
        cap=5,
        runners=standard_runners(VOCAB),
        heart=[UNPARSABLE, NORMAL["heart"]],
        check_m3=False,
    )

    assert study.codes == ["forced_template", "final_check_failed"]
    assert [(f.code.value, f.detail) for f in study.state.failures][1] == (
        "final_check_failed",
        "coverage",
    )
    assert study.texts == [t for t in NEGATIVES if t != "No big heart."]
    assert study.state.regions["heart"].status is RegionStatus.PENDING
    assert study.state.report is not None and study.state.report.source == "template"
    assert study.state.report.final_check.coverage is False
    assert [s.node_id for s in study.state.path][-1] == "assess_heart"
