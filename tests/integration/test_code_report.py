"""Spec v0.7.3 Appendix C.6: the statements for the next consistency check after decision W-1
(GENERATE_REPORT has no LLM call). They are checked on the seed graph with the spec
vocabulary, and on the integration corpus: the demo run's five seed scenarios
(scripts/demo_run.py), run through the standard runners on scripted backends."""

import itertools
from collections.abc import Callable
from typing import Any

import pytest

from chestxpg.backends.scripted import (
    ScriptedClassifier,
    ScriptedController,
    ScriptedGuidance,
    ScriptedTextLLM,
    ScriptedVLM,
)
from chestxpg.enums import Arm, FailureCode, Split
from chestxpg.executor import StudyInput, execute, reserve_at_start
from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    RunnerConfig,
    load_classifier_table,
    plan_report,
    standard_runners,
)
from chestxpg.executor.scripted import make_backends
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.state import ReportSource, State
from chestxpg.tracing import RunLog, load_run
from chestxpg.validation import (
    DEFAULT_TEMPLATE_MANIFEST,
    CheckId,
    load_template_ids,
    validate,
    validate_file,
)
from chestxpg.vocab import load_vocabulary
from tests.conftest import FIXTURES_DIR, REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.runs import demo
from tests.fakes.tracer import StepRecordingTracer
from tests.unit.tracing.conftest import counting_clock

pytestmark = pytest.mark.integrity

VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
TEMPLATES = load_template_ids(REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST)
# the concepts the classifier table maps to: B9 checks SECOND_READ targets (decision 0019)
CLASSIFIER = frozenset(
    row.concept
    for row in load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, VOCAB).values()
)
SEED = GraphRegistry(REPO_ROOT / DEFAULT_REGISTRY_DIR).get("seed-v0-draft")
GENERATE, FINAL = "generate_report", "final_check"


def _timer() -> Callable[[], float]:
    ticks = itertools.count()
    return lambda: float(next(ticks))


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> RunLog:
    out = tmp_path_factory.mktemp("runs")
    run_dir = demo().run_demo(out, clock=counting_clock(), timer=_timer(), code_version="test")
    run: RunLog = load_run(run_dir)
    assert len(run.studies) == len(demo().SCENARIOS) == 5
    return run


def _calls_at(run: RunLog, study_hash: str, node_id: str) -> int:
    return sum(c.study_hash == study_hash and c.node_id == node_id for c in run.calls)


def _scenario(arm: Arm, name: str) -> State:
    """One of the demo's scenarios on the demo graph, as arm D or as an evolved graph's run
    (arm F, run 1)."""
    script = demo()
    (scenario,) = [s for s in script.SCENARIOS if s.name == name]
    scripts: dict[str, list[Any]] = {"quality_v1": [script.QUALITY]}
    for region, read in {**script._normal_reads(VOCAB), **scenario.reads}.items():
        scripts[f"assess_region:{region}"] = [read]
    for template, reply in scenario.zooms.items():
        scripts[template] = [reply]
    table = load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, VOCAB)
    return execute(
        script.demo_graph(SEED),
        StudyInput(
            study_id=scenario.study_id,
            split=Split.DEV,
            arm=arm,
            run=1 if arm is Arm.F else None,
            image_ref="none",
        ),
        vocabulary=VOCAB,
        backends=make_backends(
            ScriptedGuidance(list(scenario.guidance)),
            ScriptedController(list(scenario.controller)),
            vlm=ScriptedVLM(scripts),
            text_llm=ScriptedTextLLM(),
            classifier=ScriptedClassifier(scenario.probabilities),
        ),
        tracer=StepRecordingTracer(),
        runners=standard_runners(VOCAB, RunnerConfig(classifier_table=table)),
    )


# 1. GENERATE_REPORT makes no model call; the report is plan_report in the fixed order


def test_statement_1_no_call_at_generate_report_and_the_report_is_the_rendering(
    corpus: RunLog,
) -> None:
    for study in corpus.studies:
        state = study.final_state
        assert state.report is not None, study.study_hash
        assert _calls_at(corpus, study.study_hash, GENERATE) == 0
        assert GENERATE in [s.node_id for s in state.path]
        assert state.report.sentences == plan_report(state, VOCAB)
        assert state.report.source is ReportSource.WRITER


@pytest.mark.parametrize("name", ["consolidation-right-indeterminate", "cardiomegaly-probable"])
def test_statement_1_arms_d_and_f_render_reports_identically(name: str) -> None:
    arm_d, arm_f = _scenario(Arm.D, name), _scenario(Arm.F, name)

    assert arm_d.report is not None and arm_f.report is not None
    assert arm_d.report.sentences == arm_f.report.sentences
    assert arm_d.report.text == arm_f.report.text
    assert any(s.kind.value == "finding" for s in arm_d.report.sentences)


def test_statement_1_the_run_records_the_section_order(corpus: RunLog) -> None:
    """§2.1: the order is fixed in configuration (the vocabulary's coverage list, DR-0012
    D1) and recorded in the run manifest."""
    assert corpus.manifest.report_region_order == VOCAB.region_ids() == SEED.coverage_list


# 2. FINAL_CHECK makes one call, never regenerates, never replaces the report


def test_statement_2_final_check_makes_no_call_and_keeps_the_report(corpus: RunLog) -> None:
    """Its advisory review was removed (researcher decision 2026-11-19)."""
    for study in corpus.studies:
        state = study.final_state
        assert _calls_at(corpus, study.study_hash, FINAL) == 0, study.study_hash
        assert state.report is not None and state.report.version == 1
        assert study.report_versions == [state.report]
        assert all(f.code is not FailureCode.FORCED_TEMPLATE for f in state.failures)


# 3. the seed's worst case and reserve


def test_statement_3_the_seed_s_worst_case_is_28_and_its_reserve_14() -> None:
    """30 and 16 under spec v0.7.3 §2.3, less the final check's review (researcher decision
    2026-11-19) and the verifier's (researcher decision 2026-11-23)."""

    def capped(cap: int) -> Any:
        return SEED.model_copy(update={"budget": SEED.budget.model_copy(update={"max_calls": cap})})

    assert validate(capped(28), VOCAB, TEMPLATES, classifier_concepts=CLASSIFIER).ok
    over = validate(capped(27), VOCAB, TEMPLATES, classifier_concepts=CLASSIFIER)
    assert [f.message for f in over.failed] == ["worst-case path needs 28 calls; cap is 27"]
    assert SEED.budget.reserved_for_guaranteed == reserve_at_start(SEED, VOCAB) == 14


# 4. F2 and F4 fail I4


@pytest.mark.parametrize("variant", ["f2", "f4"])
def test_statement_4_a_graph_using_f2_or_f4_fails_i4(variant: str) -> None:
    graphs = FIXTURES_DIR / "graphs"
    vocabulary = load_vocabulary(FIXTURES_DIR / "vocab" / "validator.yaml")
    templates = frozenset((graphs / "templates.txt").read_text(encoding="utf-8").split())

    result = validate_file(
        graphs / "invalid" / f"I4_removed_variant_{variant}.json", vocabulary, templates
    )

    assert {f.check for f in result.failed} == {CheckId.I4}
    assert any("whitelist F1" in f.message for f in result.failed)


# 5. unsupported_negative is zero on the integration corpus


def test_statement_5_no_unsupported_negative_on_the_integration_corpus(corpus: RunLog) -> None:
    removed = [
        (study.study_hash, f.detail)
        for study in corpus.studies
        for f in study.final_state.failures
        if f.code is FailureCode.UNSUPPORTED_NEGATIVE
    ]

    assert removed == []
    assert all(s.final_state.report.final_check.negative_provenance for s in corpus.studies)  # type: ignore[union-attr]
