"""The report export reads arm A's logs too (spec v0.7 B2.16; decisions 0015, 0016): each study's
Findings text from a single-pass run, in a report file labelled machine-generated, with the arm
label `A`, so that arm A is scored like every other arm."""

from pathlib import Path

import pytest

from chestxpg.arms import SinglePassManifest, SinglePassStudy, SinglePassTracer, run_single_pass
from chestxpg.backends.scripted import EMPTY, ScriptedFreeTextVLM
from chestxpg.data.report_files import MACHINE_GENERATED_NOTICE, read_report_file
from chestxpg.enums import Arm, Split
from chestxpg.evaluation.exports import export_generated
from chestxpg.tracing import BACKEND_KIND, BackendKind

pytestmark = pytest.mark.integrity

STUDIES = [SinglePassStudy(study_id=f"{n:064x}", image_ref=f"{n:064x}") for n in (1, 2)]


def _single_pass_run(root: Path) -> Path:
    run_dir = root / "run-a"
    manifest = SinglePassManifest(
        run_id="run-a",
        arm=Arm.A,
        split=Split.TEST,
        config={BACKEND_KIND: BackendKind.SCRIPTED.value},
        code_version="test",
    )
    with SinglePassTracer(run_dir, manifest) as tracer:
        run_single_pass(STUDIES, ScriptedFreeTextVLM(["Clear lungs.", EMPTY]), tracer)
    return run_dir


def test_an_arm_a_run_is_exported_with_its_findings(tmp_path: Path) -> None:
    out = tmp_path / "generated_A.jsonl"

    exported = export_generated(_single_pass_run(tmp_path), out)

    read = read_report_file(out, "generated")
    assert read.header.label == "A"
    assert read.header.machine_generated and read.header.notice == MACHINE_GENERATED_NOTICE
    assert read.header.simulated is True
    assert read.header.source["run_id"] == "run-a"
    assert read.texts == {STUDIES[0].study_id: "Clear lungs.", STUDIES[1].study_id: ""}
    assert (exported.label, exported.studies, exported.empty_reports) == ("A", 2, 1)
