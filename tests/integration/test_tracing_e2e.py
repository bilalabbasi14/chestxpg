"""The 7b end-to-end studies, traced through JsonlTracer, loaded and summarised (spec §12.3,
§10.2, §14 M3; decisions 0010, 0011).

Each scripted scenario of `test_pipeline_e2e.py` runs into its own run directory under
tmp_path; the measures must match what the scenario scripts (e.g. the parse-failure study
gives one not_assessed region with one limitation sentence).
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data import TEST_HASH_KEY, study_hash
from chestxpg.enums import Arm, Split
from chestxpg.executor.runners import standard_runners
from chestxpg.tracing import (
    JsonlTracer,
    MeasureSummary,
    RunLog,
    RunManifest,
    load_run,
    summarize,
)
from tests.integration.test_pipeline_e2e import (
    UNPARSABLE,
    VOCAB,
    Study,
    _graph,
    f,
    yn,
)
from tests.unit.tracing.conftest import counting_clock, run_files

pytestmark = pytest.mark.integrity

RUN_ID = "run"  # ExecutorConfig's default run ID, which the records carry


class Traced:
    """One scenario run into `run_dir`, then loaded and summarised."""

    def __init__(self, run_dir: Path, *, cap: int | None = None, **study: Any) -> None:
        manifest = RunManifest.for_run(
            run_id=RUN_ID,
            arm=Arm.D,
            split=Split.DEV,
            graph=_graph(cap),
            vocabulary=VOCAB,
            config={"cap": cap},
            code_version="test",
        )
        with JsonlTracer(run_dir, manifest=manifest, clock=counting_clock()) as tracer:
            self.study = Study(
                cap=cap,
                tracer=tracer,
                study_id=study_hash(run_dir.name, TEST_HASH_KEY),
                **study,
            )
        self.run: RunLog = load_run(run_dir)
        self.summary: MeasureSummary = summarize(run_dir, vocabulary=VOCAB)
        (self.group,) = self.summary.groups

    def rate(self, name: str) -> tuple[int, int]:
        rate = getattr(self.group, name)
        return (rate.numerator, rate.denominator)

    def failures(self) -> dict[str, int]:
        return {code: c.total for code, c in self.group.failures_by_code.items() if c.total}


@pytest.fixture
def traced(tmp_path: Path) -> Callable[..., Traced]:
    def run(name: str, **study: Any) -> Traced:
        return Traced(tmp_path / name, **study)

    return run


def _consistent(t: Traced) -> None:
    """What every traced study must satisfy: one study, nothing truncated, the logged final
    state is the returned state, and the per-call log adds up to the study totals."""
    assert t.run.problems == []
    (record,) = t.run.studies
    assert record.final_state == t.study.state
    assert record.totals.calls == len(t.run.calls)
    assert sum(node.calls for node in t.group.per_node.values()) == len(t.run.calls)
    decide_visits = [s for s in t.study.state.path if s.node_id.startswith("decide_")]
    assert len(t.run.decisions) == len(decide_visits)
    assert t.run.manifest.code_version == "test"


def test_normal_study(traced: Callable[..., Traced]) -> None:
    t = traced("normal")
    _consistent(t)

    assert t.rate("region_coverage") == (4, 4)
    assert t.rate("traceability_structural") == t.rate("traceability_verified") == (3, 3)
    assert t.failures() == {}
    assert t.rate("unanswered_pertinent_negatives") == (0, 5)
    assert t.group.study_normal["true"] == 1


def test_parse_failure_gives_one_not_assessed_region_with_one_limitation_sentence(
    traced: Callable[..., Traced],
) -> None:
    t = traced("parse-failure", heart=[UNPARSABLE, UNPARSABLE])
    _consistent(t)

    assert {r: (x.numerator, x.denominator) for r, x in t.group.not_assessed_by_region.items()} == {
        "heart": (1, 1),
        "lung_left": (0, 1),
        "lung_right": (0, 1),
        "pleura": (0, 1),
    }
    assert t.rate("limitation_sentence_rate") == (1, 1)
    assert t.group.limitation_sentences_per_study.total == 1
    assert t.rate("traceability_verified") == (3, 3)  # incl. the limitation sentence
    assert t.failures() == {"parse_fail": 1}
    assert t.group.study_normal["undetermined"] == 1


def test_empty_reply_is_refused(traced: Callable[..., Traced]) -> None:
    empty: dict[str, Any] = {"findings": [], "yes_no": []}
    t = traced("empty-reply", pleura=[empty, empty])
    _consistent(t)

    assert t.failures() == {"refused": 1}
    assert t.group.not_assessed_by_region["pleura"].numerator == 1
    assert t.rate("limitation_sentence_rate") == (1, 1)


def test_out_of_schema_concepts(traced: Callable[..., Traced]) -> None:
    t = traced(
        "out-of-schema",
        lung_left={
            "findings": [
                f("lung_left", "free air", side="left"),  # synonym
                f("lung_left", "small calcified granuloma", side="left"),  # OTHER
                f("lung_left", "a 30% density", side="left"),  # dropped
            ],
            "yes_no": [yn("lung_left", "AIR_LEAK", "present_definite")],
        },
    )
    _consistent(t)

    assert t.failures() == {"concept_unmapped": 1}
    assert t.group.other_rate.numerator == 1
    assert t.rate("studies_with_other") == (1, 1)


def test_bilateral_merge_is_not_counted_twice(traced: Callable[..., Traced]) -> None:
    t = traced(
        "bilateral",
        lung_right={
            "findings": [f("lung_right", "LUNG_SPOT", side="right")],
            "yes_no": [yn("lung_right", "AIR_LEAK")],
        },
        lung_left={
            "findings": [f("lung_left", "LUNG_SPOT", side="left")],
            "yes_no": [yn("lung_left", "AIR_LEAK")],
        },
    )
    _consistent(t)

    merged = [e for e in t.study.state.evidence if e.derived_from]
    assert len(merged) == 1
    assert t.group.other_rate.denominator == len(t.study.state.evidence) - 1
    assert t.rate("traceability_verified") == (4, 4)


def test_zoom_calls_appear_per_node(traced: Callable[..., Traced]) -> None:
    t = traced(
        "zoom",
        lung_right={
            "findings": [f("lung_right", "AIR_LEAK", "indeterminate", side="right")],
            "yes_no": [yn("lung_right", "AIR_LEAK", "indeterminate")],
        },
        zoom=[{"assertion": "present_definite", "side": "right"}],
    )
    _consistent(t)

    assert t.group.per_node["zoom_lung_right"].calls == 1


def test_budget_exhaustion_is_a_forced_template_caused_by_the_budget(
    traced: Callable[..., Traced],
) -> None:
    # five calls run out at the heart read (worst case 2): after the reads no guaranteed node
    # costs a call (researcher decisions 2026-11-19 and 2026-11-23)
    heart = [UNPARSABLE, {"findings": [], "yes_no": [yn("heart", "BIG_HEART")]}]
    t = traced("budget", cap=5, runners=standard_runners(VOCAB), heart=heart, check_m3=False)
    _consistent(t)

    causes = {cause: c.total for cause, c in t.group.forced_template_by_cause.items()}
    assert causes == {"budget": 1, "unknown": 0}  # the only cause (spec v0.7.3 §2.6)


def test_tracing_the_same_study_twice_gives_identical_logs(tmp_path: Path) -> None:
    """Scripted models, an injected clock: the logs are byte-identical (§12.4)."""
    Traced(tmp_path / "a" / "same")
    Traced(tmp_path / "b" / "same")

    assert run_files(tmp_path / "a" / "same") == run_files(tmp_path / "b" / "same")
