"""The report export from run logs (spec v0.7 B2.16, §6 step 5, §13 item 1; decision 0015).

Each study's final report text, keyed by study hash, in a report file whose header labels it
machine-generated and names the run: run ID, arm (with the evolution run number for arm F),
split, graph, vocabulary and code version, and whether the outputs were scripted. An empty
report (after a second `system_fail`, §5.2) is exported as empty and counted. The run logs are
read, never changed. Run by scripts/export_reports.py.

Arm A's single-pass logs (decision 0016) are read too: each study's Findings text, labelled
`A`; their header names the run ID, split and code version, as they have no graph.
"""

from dataclasses import dataclass
from pathlib import Path

from chestxpg.arms import SinglePassRun, is_single_pass_run, load_single_pass_run
from chestxpg.data.errors import DataFileError
from chestxpg.data.report_files import (
    MACHINE_GENERATED_NOTICE,
    ReportFileHeader,
    ReportKind,
    write_report_file,
)
from chestxpg.enums import Arm
from chestxpg.evaluation.errors import EvaluationError
from chestxpg.tracing import BACKEND_KIND, BackendKind, RunLog, load_run


@dataclass(frozen=True)
class GeneratedExport:
    label: str
    studies: int
    empty_reports: int
    simulated: bool | None
    output_sha256: str


def generated_reports(run: RunLog) -> tuple[ReportFileHeader, dict[str, str]]:
    """The header and the texts of one run. Raises `EvaluationError` for a log with problems,
    without studies, with a study twice or without its final report, or (arm F) mixing
    evolution run numbers."""
    if run.problems:
        raise EvaluationError(f"the run log has {len(run.problems)} problems")
    texts: dict[str, str] = {}
    numbers: set[int | None] = set()
    for record in run.studies:
        if record.study_hash in texts:
            raise EvaluationError("a study appears twice in the run log")
        report = record.final_state.report
        if report is None:
            raise EvaluationError("a study record has no final report")
        texts[record.study_hash] = report.text
        numbers.add(record.final_state.run)
    if not texts:
        raise EvaluationError("the run log has no studies")
    if len(numbers) > 1:
        raise EvaluationError("the run log mixes evolution run numbers")
    (number,) = numbers
    manifest = run.manifest
    label = (
        f"{manifest.arm.value}{number}" if manifest.arm is Arm.F and number else manifest.arm.value
    )
    simulated = _simulated(manifest.config)
    header = ReportFileHeader(
        kind=ReportKind.GENERATED,
        label=label,
        machine_generated=True,
        notice=MACHINE_GENERATED_NOTICE,
        simulated=simulated,
        studies=len(texts),
        source={
            "run_id": manifest.run_id,
            "arm": manifest.arm.value,
            "evolution_run": number,
            "split": manifest.split.value,
            "graph_id": manifest.graph_id,
            "graph_sha256": manifest.graph_sha256,
            "vocabulary_sha256": manifest.vocabulary_sha256,
            "code_version": manifest.code_version,
            "empty_reports": sum(text == "" for text in texts.values()),
        },
    )
    return header, texts


def single_pass_reports(run: SinglePassRun) -> tuple[ReportFileHeader, dict[str, str]]:
    """The header and the texts of an arm-A run; refused like `generated_reports`."""
    texts: dict[str, str] = {}
    for record in run.studies:
        if record.study_hash in texts:
            raise EvaluationError("a study appears twice in the run log")
        texts[record.study_hash] = record.findings
    if not texts:
        raise EvaluationError("the run log has no studies")
    manifest = run.manifest
    header = ReportFileHeader(
        kind=ReportKind.GENERATED,
        label=manifest.arm.value,
        machine_generated=True,
        notice=MACHINE_GENERATED_NOTICE,
        simulated=_simulated(manifest.config),
        studies=len(texts),
        source={
            "run_id": manifest.run_id,
            "arm": manifest.arm.value,
            "split": manifest.split.value,
            "code_version": manifest.code_version,
            "empty_reports": sum(text == "" for text in texts.values()),
        },
    )
    return header, texts


def _simulated(config: dict[str, object]) -> bool | None:
    kind = config.get(BACKEND_KIND)
    return {BackendKind.SCRIPTED.value: True, BackendKind.MODEL.value: False}.get(str(kind))


def export_generated(run_dir: Path, out: Path) -> GeneratedExport:
    """Write one run's report file to `out` (never overwritten). Raises `RunLogError` for a
    run directory that cannot be read, `EvaluationError` as `generated_reports`, and
    `DataFileError` for an existing output."""
    if out.exists():  # before reading anything
        raise DataFileError(f"{out.name}: already exists")
    if is_single_pass_run(run_dir):
        try:
            header, texts = single_pass_reports(load_single_pass_run(run_dir))
        except ValueError as error:
            raise EvaluationError(f"arm A log: {error}") from None
    else:
        header, texts = generated_reports(load_run(run_dir))
    sha256 = write_report_file(out, header, texts)
    empty = header.source["empty_reports"]
    return GeneratedExport(
        label=header.label,
        studies=header.studies,
        empty_reports=empty if isinstance(empty, int) else 0,
        simulated=header.simulated,
        output_sha256=sha256,
    )
