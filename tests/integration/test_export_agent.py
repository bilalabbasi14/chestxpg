"""Exporting an arm-B run's final Findings for scoring (decision 0021; decision 0015 report
files): the revised text where the agent revised, the draft otherwise."""

from pathlib import Path

import pytest

from chestxpg.arms import (
    AgentBackends,
    AgentManifest,
    AgentRules,
    AgentStudy,
    AgentTracer,
    run_agent,
)
from chestxpg.backends.scripted import (
    ScriptedClassifier,
    ScriptedController,
    ScriptedFreeTextVLM,
    ScriptedGuidance,
    ScriptedVLM,
)
from chestxpg.data.report_files import read_report_file
from chestxpg.enums import Arm, Side, Split
from chestxpg.evaluation.exports import export_generated
from chestxpg.tracing import BACKEND_KIND, BackendKind

pytestmark = pytest.mark.integrity

STUDIES = [AgentStudy(study_id=f"{n:064x}", image_ref=f"{n:064x}") for n in (1, 2)]


def _agent_run(root: Path) -> Path:
    run_dir = root / "run-b"
    manifest = AgentManifest(
        run_id="run-b", arm=Arm.B, split=Split.PILOT,
        config={BACKEND_KIND: BackendKind.SCRIPTED.value}, code_version="test",
    )  # fmt: skip
    backends = AgentBackends(
        vlm=ScriptedVLM({}),
        free_text=ScriptedFreeTextVLM(["Clear lungs.", "Revised: small effusion.", "Normal."]),
        guidance=ScriptedGuidance(),
        # study 1: second read, then finish (revised); study 2: finish (the draft)
        controller=ScriptedController(["second_read", "finish", "finish"]),
        classifier=ScriptedClassifier({"Effusion": 0.9}),
    )
    rules = AgentRules(
        max_calls=9, crops={Side.LEFT: "crop:left", Side.RIGHT: "crop:right"},
        thresholds={"Effusion": 0.75}, advice_max_new_tokens=None,
        asserts_finding=lambda advice: False, suggested_action=lambda advice: None,
    )  # fmt: skip
    with AgentTracer(run_dir, manifest) as tracer:
        run_agent(STUDIES, backends, rules, tracer)
    return run_dir


def test_an_arm_b_run_is_exported_with_its_final_findings(tmp_path: Path) -> None:
    out = tmp_path / "generated_B.jsonl"

    exported = export_generated(_agent_run(tmp_path), out)

    read = read_report_file(out, "generated")
    assert read.header.label == "B"
    assert read.header.simulated is True
    assert read.header.source["run_id"] == "run-b"
    assert read.texts == {
        STUDIES[0].study_id: "Revised: small effusion.",
        STUDIES[1].study_id: "Normal.",
    }
    assert (exported.label, exported.studies, exported.empty_reports) == ("B", 2, 0)
