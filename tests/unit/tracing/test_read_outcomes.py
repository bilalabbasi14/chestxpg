"""What the region reads and zooms of a run answered (decision 0020): per concept, the studies
whose region reads assert it present (definite or probable), else indeterminate, else absent,
else not at all; and each zoom's answer. Read from the parsed replies in the call log, so the
count shows the prompts' effect before the verifier changes anything. Next to it, the same
count over each study's final evidence: what was kept (decision 0020 amendment 2026-11-20)."""

from pathlib import Path
from typing import Any

from chestxpg.enums import Assertion, Outcome, Side, Zone
from chestxpg.state import EvidenceEntry
from chestxpg.tracing import JsonlTracer, load_run, read_outcomes
from tests.unit.tracing.conftest import bare_state, call, counting_clock, manifest, study

CONCEPTS = ["AIR_LEAK", "BIG_HEART", "LUNG_SPOT", "PLEURAL_FLUID"]


def _reply(findings: list[tuple[str, str]], answers: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "findings": [{"concept": c, "assertion": a} for c, a in findings],
        "yes_no": [{"concept": c, "answer": a} for c, a in answers],
    }


def _kept(name: str, concept: str, assertion: Assertion, region: str) -> EvidenceEntry:
    return EvidenceEntry(
        entry_id=f"{name}-{concept}",
        concept=concept,
        assertion=assertion,
        side=Side.NA,
        zone=Zone.NA,
        severity="n/a",
        region=region,
        source_node=f"assess_{region}",
        input="full_image",
        call_id=f"{name}-assess_{region}",
    )


# s1's final evidence: the pleura's probable air leak hedged by the verifier, the fluid absent;
# s2 kept nothing (its "air leak" was no concept ID, its heart read did not parse)
KEPT = {
    "s1": [
        _kept("s1", "AIR_LEAK", Assertion.INDETERMINATE, "pleura"),
        _kept("s1", "PLEURAL_FLUID", Assertion.ABSENT, "pleura"),
    ],
    "s2": [],
}


def _run(tmp_path: Path) -> Path:
    calls = [
        call(
            "s1",
            "assess_lung_right",
            parsed_output=_reply([("LUNG_SPOT", "indeterminate")], [("AIR_LEAK", "absent")]),
        ),
        call(
            "s1",
            "assess_pleura",
            parsed_output=_reply([("AIR_LEAK", "present_probable")], [("PLEURAL_FLUID", "absent")]),
        ),
        call(
            "s2",
            "assess_lung_right",
            parsed_output=_reply(
                [("air leak", "present_definite")], [("AIR_LEAK", "indeterminate")]
            ),
        ),
        # an unparsable read says nothing
        call(
            "s2", "assess_heart", parsed_output=None, raw_output="nope", status=Outcome.PARSE_FAIL
        ),
        call(
            "s1",
            "zoom_lung_right",
            template_id="zoom:AIR_LEAK",
            parsed_output={"assertion": "indeterminate"},
        ),
        call(
            "s2",
            "zoom_lung_right",
            template_id="zoom:AIR_LEAK",
            parsed_output={"assertion": "absent"},
        ),
        call(
            "s2",
            "zoom_lung_right",
            template_id="zoom:AIR_LEAK",
            parsed_output=None,
            status=Outcome.PARSE_FAIL,
        ),
    ]
    path = tmp_path / "run"
    with JsonlTracer(path, manifest=manifest(), clock=counting_clock()) as tracer:
        for record in calls:
            tracer.log_call(record)
        for name in ("s1", "s2"):
            state = bare_state(name).model_copy(update={"evidence": KEPT[name]})
            tracer.log_study(study(state))
    return path


def test_each_study_counts_once_per_concept(tmp_path: Path) -> None:
    """Present (either certainty) over indeterminate over absent over nothing."""
    outcomes = read_outcomes(load_run(_run(tmp_path)), CONCEPTS)

    assert outcomes.studies == 2
    counts = {
        c: (o.present, o.indeterminate, o.absent, o.not_read) for c, o in outcomes.concepts.items()
    }
    assert counts == {
        "AIR_LEAK": (1, 1, 0, 0),  # s1: the pleura's probable over the lung's absent
        "BIG_HEART": (0, 0, 0, 2),  # s2's heart read did not parse
        "LUNG_SPOT": (0, 1, 0, 1),
        "PLEURAL_FLUID": (0, 0, 1, 1),
    }


def test_the_evidence_kept_is_counted_the_same_way(tmp_path: Path) -> None:
    """Per concept, each study by its final evidence's strongest assertion, else none: the
    parser's drops and the verifier's changes show against what the reads said."""
    outcomes = read_outcomes(load_run(_run(tmp_path)), CONCEPTS)

    kept = {c: (o.present, o.indeterminate, o.absent, o.not_read) for c, o in outcomes.kept.items()}
    assert kept == {
        "AIR_LEAK": (0, 1, 0, 1),  # said present in s1 and s2; kept as indeterminate in s1
        "BIG_HEART": (0, 0, 0, 2),
        "LUNG_SPOT": (0, 0, 0, 2),  # said indeterminate in s1, kept nowhere
        "PLEURAL_FLUID": (0, 0, 1, 1),
    }


def test_a_concept_named_otherwise_is_not_counted(tmp_path: Path) -> None:
    """s2's "air leak" is not a concept ID: the item parser maps or drops such items, and the
    count reads the IDs only."""
    outcomes = read_outcomes(load_run(_run(tmp_path)), CONCEPTS)

    assert outcomes.concepts["AIR_LEAK"].present == 1


def test_each_zoom_call_counts_its_answer(tmp_path: Path) -> None:
    outcomes = read_outcomes(load_run(_run(tmp_path)), CONCEPTS)

    assert outcomes.zooms == {
        "present_definite": 0,
        "present_probable": 0,
        "indeterminate": 1,
        "absent": 1,
        "unparsed": 1,
    }
