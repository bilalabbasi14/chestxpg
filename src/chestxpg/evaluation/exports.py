"""The report export from run logs (spec v0.7 B2.16, §6 step 5, §13 item 1; decision 0015).

Each study's final report text, keyed by study hash, in a report file whose header labels it
machine-generated and names the run: run ID, arm (with the evolution run number for arm F),
split, graph, vocabulary and code version, and whether the outputs were scripted. An empty
report (after a second `system_fail`, §5.2) is exported as empty and counted. The run logs are
read, never changed. Run by scripts/export_reports.py.

Arm A's single-pass logs (decision 0016) are read too: each study's Findings text, labelled
`A`; their header names the run ID, split and code version, as they have no graph.

A smoke-test run (split SMOKE, decision 0016) is refused unless the caller passes
`allow_smoke`: its outputs come from placeholder templates and must not be scored by accident.
When allowed, its header's source says `smoke_test: true`.
"""

from dataclasses import dataclass
from pathlib import Path

from chestxpg.arms import (
    AgentRun,
    SinglePassRun,
    is_agent_run,
    is_single_pass_run,
    load_agent_run,
    load_single_pass_run,
)
from chestxpg.data.errors import DataFileError
from chestxpg.data.report_files import (
    MACHINE_GENERATED_NOTICE,
    ReportFileHeader,
    ReportKind,
    write_report_file,
)
from chestxpg.enums import Arm, Split
from chestxpg.evaluation.errors import EvaluationError
from chestxpg.tracing import BACKEND_KIND, BackendKind, RunLog, load_run


@dataclass(frozen=True)
class GeneratedExport:
    label: str
    studies: int
    empty_reports: int
    simulated: bool | None
    output_sha256: str
    smoke_test: bool = False


def generated_reports(
    run: RunLog, *, allow_smoke: bool = False
) -> tuple[ReportFileHeader, dict[str, str]]:
    """The header and the texts of one run. Raises `EvaluationError` for a smoke-test run unless
    `allow_smoke`, a log with problems, without studies, with a study twice or without its final
    report, or (arm F) mixing evolution run numbers."""
    _refuse_smoke(run.manifest.split, run.manifest.run_id, allow_smoke)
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
            "smoke_test": manifest.split is Split.SMOKE,
        },
    )
    return header, texts


def single_pass_reports(
    run: SinglePassRun | AgentRun, *, allow_smoke: bool = False
) -> tuple[ReportFileHeader, dict[str, str]]:
    """The header and the texts of an arm-A or arm-B run (each study's final Findings);
    refused like `generated_reports`."""
    _refuse_smoke(run.manifest.split, run.manifest.run_id, allow_smoke)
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
            "smoke_test": manifest.split is Split.SMOKE,
        },
    )
    return header, texts


def _refuse_smoke(split: Split, run_id: str, allow_smoke: bool) -> None:
    if split is Split.SMOKE and not allow_smoke:
        raise EvaluationError(
            f"run {run_id} is a smoke test (split SMOKE): its outputs are not for scoring; "
            "ask for it explicitly (allow_smoke, --allow-smoke)"
        )


def _simulated(config: dict[str, object]) -> bool | None:
    kind = config.get(BACKEND_KIND)
    return {BackendKind.SCRIPTED.value: True, BackendKind.MODEL.value: False}.get(str(kind))


def export_generated(run_dir: Path, out: Path, *, allow_smoke: bool = False) -> GeneratedExport:
    """Write one run's report file to `out` (never overwritten). Raises `RunLogError` for a
    run directory that cannot be read, `EvaluationError` as `generated_reports`, and
    `DataFileError` for an existing output."""
    if out.exists():  # before reading anything
        raise DataFileError(f"{out.name}: already exists")
    if is_agent_run(run_dir):
        try:
            agent = load_agent_run(run_dir)
        except ValueError as error:
            raise EvaluationError(f"arm B log: {error}") from None
        header, texts = single_pass_reports(agent, allow_smoke=allow_smoke)
    elif is_single_pass_run(run_dir):
        try:
            single_pass = load_single_pass_run(run_dir)
        except ValueError as error:
            raise EvaluationError(f"arm A log: {error}") from None
        header, texts = single_pass_reports(single_pass, allow_smoke=allow_smoke)
    else:
        header, texts = generated_reports(load_run(run_dir), allow_smoke=allow_smoke)
    sha256 = write_report_file(out, header, texts)
    empty = header.source["empty_reports"]
    return GeneratedExport(
        label=header.label,
        studies=header.studies,
        empty_reports=empty if isinstance(empty, int) else 0,
        simulated=header.simulated,
        output_sha256=sha256,
        smoke_test=header.source.get("smoke_test") is True,
    )
