"""Read a run directory back into typed records (decision 0011).

Every line is validated against the model of its file. A last line without its newline is
what a crash mid-write leaves: it is skipped and reported in `problems`. Any other bad line,
a record in the wrong file or an unknown log schema is an error.

Log schemas 1 and 2 are read. Step records (schema 2, decision 0013) are read from
`steps.jsonl` when present; without the file, `RunLog.steps` is None.
"""

import json
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError

from chestxpg.tracing.errors import RunLogError
from chestxpg.tracing.records import (
    LOG_SCHEMA,
    SUPPORTED_LOG_SCHEMAS,
    CallRecord,
    DecisionRecord,
    RunManifest,
    StepRecord,
    StudyRecord,
)
from chestxpg.tracing.writers import MANIFEST_FILE, RECORD_FILES

R = TypeVar("R", bound=BaseModel)


class LogProblem(BaseModel):
    """A tolerated problem in a run directory (a truncated last line)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: str
    line: int
    message: str


class RunLog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    manifest: RunManifest
    calls: list[CallRecord]
    decisions: list[DecisionRecord]
    studies: list[StudyRecord]
    problems: list[LogProblem]
    steps: list[StepRecord] | None = None  # None: the run has no steps.jsonl (schema 1)


def load_run(run_dir: Path) -> RunLog:
    """The manifest and every record of `run_dir`. Raises `RunLogError`."""
    manifest = _load_manifest(run_dir)
    problems: list[LogProblem] = []
    calls = _load_lines(run_dir, "call", CallRecord, problems)
    decisions = _load_lines(run_dir, "decision", DecisionRecord, problems)
    studies = _load_lines(run_dir, "study", StudyRecord, problems)
    steps = None
    if (run_dir / RECORD_FILES["step"]).is_file():
        steps = _load_lines(run_dir, "step", StepRecord, problems, schemas=frozenset({LOG_SCHEMA}))
    return RunLog(
        manifest=manifest,
        calls=calls,
        decisions=decisions,
        studies=studies,
        problems=problems,
        steps=steps,
    )


def _load_manifest(run_dir: Path) -> RunManifest:
    path = run_dir / MANIFEST_FILE
    if not path.is_file():
        raise RunLogError("manifest_missing", "no run manifest", file=MANIFEST_FILE)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise RunLogError("manifest_invalid", str(e), file=MANIFEST_FILE) from None
    _check_schema(data, MANIFEST_FILE, None)
    try:
        return RunManifest.model_validate(data)
    except ValidationError as e:
        raise RunLogError("manifest_invalid", str(e), file=MANIFEST_FILE) from None


def _load_lines(
    run_dir: Path,
    kind: str,
    model: type[R],
    problems: list[LogProblem],
    *,
    schemas: frozenset[int] = SUPPORTED_LOG_SCHEMAS,
) -> list[R]:
    name = RECORD_FILES[kind]
    path = run_dir / name
    if not path.is_file():
        return []
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as e:
        raise RunLogError("line_invalid", f"not UTF-8: {e}", file=name) from None
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()  # the file ends with a complete line
    elif lines:
        problems.append(
            LogProblem(
                file=name,
                line=len(lines),
                message="truncated last line (no newline; a crash mid-write); skipped",
            )
        )
        lines.pop()
    records: list[R] = []
    for number, line in enumerate(lines, start=1):
        try:
            data: Any = json.loads(line)
        except json.JSONDecodeError as e:
            raise RunLogError("line_invalid", f"not JSON: {e}", file=name, line=number) from None
        if not isinstance(data, dict) or data.get("record_type") != kind:
            raise RunLogError("line_invalid", f"not a {kind!r} record", file=name, line=number)
        _check_schema(data, name, number, schemas)
        try:
            records.append(model.model_validate(data))
        except ValidationError as e:
            raise RunLogError("line_invalid", str(e), file=name, line=number) from None
    return records


def _check_schema(
    data: Any, file: str, line: int | None, schemas: frozenset[int] = SUPPORTED_LOG_SCHEMAS
) -> None:
    schema = data.get("log_schema") if isinstance(data, dict) else None
    if isinstance(data, dict) and not (isinstance(schema, int) and schema in schemas):
        raise RunLogError(
            "schema_unsupported",
            f"log_schema {data.get('log_schema')!r}, supported: {sorted(schemas)}",
            file=file,
            line=line,
        )
