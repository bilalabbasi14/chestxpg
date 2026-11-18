"""What the region reads and zooms of a run answered (decision 0020): per concept, the studies
whose region reads assert it present (definite or probable), else indeterminate, else absent,
else not at all; and each zoom's answer. Read from the parsed replies in the call log, so the
count shows the prompts' effect before the verifier changes anything."""

from pathlib import Path
from typing import Any

from chestxpg.enums import Outcome
from chestxpg.tracing import JsonlTracer, load_run, read_outcomes
from tests.unit.tracing.conftest import bare_state, call, counting_clock, manifest, study

CONCEPTS = ["AIR_LEAK", "BIG_HEART", "LUNG_SPOT", "PLEURAL_FLUID"]


def _reply(findings: list[tuple[str, str]], answers: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "findings": [{"concept": c, "assertion": a} for c, a in findings],
        "yes_no": [{"concept": c, "answer": a} for c, a in answers],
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
            tracer.log_study(study(bare_state(name)))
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
