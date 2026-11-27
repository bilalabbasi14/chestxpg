"""Σ, the aggregator, on scripted studies traced through JsonlTracer (spec v0.8 §7.2; decision
0024). Concepts and labels are the validator fixture vocabulary's (Label B: AIR_LEAK, owner
pleura; Label C: PLEURAL_FLUID, owner pleura; Label D: BIG_HEART, owner heart)."""

import json
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data import TEST_HASH_KEY, study_hash
from chestxpg.enums import Arm, Split
from chestxpg.evolution.aggregate import (
    AggregateError,
    Statistics,
    StudyErrors,
    aggregate,
    read_gate_errors,
)
from chestxpg.tracing import JsonlTracer, RunManifest, load_run
from tests.integration.test_pipeline_e2e import VOCAB, Study, _graph, f, yn
from tests.unit.tracing.conftest import counting_clock

pytestmark = pytest.mark.integrity

ZOOMED = {
    "lung_right": {
        "findings": [f("lung_right", "AIR_LEAK", "indeterminate", side="right")],
        "yes_no": [yn("lung_right", "AIR_LEAK", "indeterminate")],
    },
    "zoom": [{"assertion": "absent"}],  # disagrees with the entry
}
HEART = {"heart": {"findings": [f("heart", "BIG_HEART")], "yes_no": []}}


def run_of(tmp_path: Path, studies: dict[str, dict[str, Any]]) -> Any:
    run_dir = tmp_path / "run"
    manifest = RunManifest.for_run(
        run_id="run", arm=Arm.D, split=Split.DEV, graph=_graph(), vocabulary=VOCAB,
        config={}, code_version="test",
    )  # fmt: skip
    with JsonlTracer(run_dir, manifest=manifest, clock=counting_clock()) as tracer:
        for name, reads in studies.items():
            Study(tracer=tracer, study_id=study_hash(name, TEST_HASH_KEY), **reads)
    return load_run(run_dir)


def h(name: str) -> str:
    return study_hash(name, TEST_HASH_KEY)


@pytest.fixture
def sigma(tmp_path: Path) -> Statistics:
    run = run_of(tmp_path, {"zoomed": ZOOMED, "heart": HEART, "normal": {}})
    errors = {
        h("zoomed"): StudyErrors(missed=frozenset({"Label B"})),
        h("heart"): StudyErrors(false=frozenset({"Label D"}), missed=frozenset({"Label C"})),
        h("normal"): StudyErrors(),
    }
    return aggregate(run, _graph(), VOCAB, errors)


def test_false_findings_go_to_the_source_node(sigma: Statistics) -> None:
    false = [(c.where, c.label, c.count) for c in sigma.errors if c.category == "false_finding"]
    assert false == [("assess_heart", "Label D", 1)]


def test_missed_findings_go_to_the_owner_region(sigma: Statistics) -> None:
    missed = {(c.where, c.label): c.count for c in sigma.errors if c.category == "missed_finding"}
    assert missed == {("pleura", "Label B"): 1, ("pleura", "Label C"): 1}
    assert sigma.errors_total == {"false_finding": 1, "missed_finding": 2}
    assert all(c.per_study == pytest.approx(1 / 3) for c in sigma.errors)


def test_a_false_finding_without_an_entry_is_untraced(tmp_path: Path) -> None:
    run = run_of(tmp_path, {"normal": {}})
    sigma = aggregate(
        run, _graph(), VOCAB, {h("normal"): StudyErrors(false=frozenset({"Label A"}))}
    )
    assert [(c.where, c.label) for c in sigma.errors] == [("untraced", "Label A")]


def test_triggered_check_usage_and_its_effect(sigma: Statistics) -> None:
    (zoom_edge,) = [e for e in sigma.edges if e.edge == "assess_lung_right -> zoom_lung_right"]
    assert (zoom_edge.relation, zoom_edge.chosen) == ("TRIGGERS", 1)
    (zoom,) = [c for c in sigma.checks if c.node == "zoom_lung_right"]
    assert (zoom.visits, zoom.acted) == (1, 1)
    assert (zoom.then_correct, zoom.then_error) == (0, 1)  # Label B missed in that study


def test_option_edge_and_guidance_usage(sigma: Statistics) -> None:
    (probe_edge,) = [e for e in sigma.edges if e.edge == "decide_pleura -> probe_pleura"]
    assert (probe_edge.relation, probe_edge.admissible, probe_edge.chosen) == ("OPTION", 0, 0)
    assert {g.decision_node for g in sigma.guidance} == {
        "decide_lung_right", "decide_lung_left", "decide_pleura", "decide_heart",
    }  # fmt: skip
    assert all(g.decisions == 3 for g in sigma.guidance)


def test_process_counts(sigma: Statistics) -> None:
    assert sigma.studies == 3
    assert set(sigma.not_assessed) == {"lung_right", "lung_left", "pleura", "heart"}
    assert sigma.calls_per_study is not None and sigma.calls_per_study > 0


def test_sigma_is_text_free(sigma: Statistics, tmp_path: Path) -> None:
    """No study hash and no report sentence reaches Σ."""
    text = sigma.model_dump_json()
    run = load_run(tmp_path / "run")
    for record in run.studies:
        assert record.study_hash not in text
        for version in record.report_versions:
            for sentence in version.sentences:
                assert sentence.text not in text


def test_every_study_needs_scores(tmp_path: Path) -> None:
    run = run_of(tmp_path, {"normal": {}})
    with pytest.raises(AggregateError):
        aggregate(run, _graph(), VOCAB, {})


def test_reads_gate_errors_from_score_rows(tmp_path: Path) -> None:
    rows = [
        {"evaluator": "chexbert", "study_hash": "s1", "measures": {
            "primary.false_findings.Label D": 1, "primary.missed_findings.Label C": 1,
            "primary.missed_findings.Label B": 0, "sensitivity.false_findings.Label A": 1}},
        {"evaluator": "radgraph", "study_hash": "s1", "measures": {}},
    ]  # fmt: skip
    (tmp_path / "scores.jsonl").write_text("\n".join(json.dumps(r) for r in rows), "utf-8")
    assert read_gate_errors(tmp_path) == {
        "s1": StudyErrors(false=frozenset({"Label D"}), missed=frozenset({"Label C"}))
    }
