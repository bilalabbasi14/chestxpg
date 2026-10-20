"""Errors of run logging (decision 0011)."""


class TracingError(ValueError):
    """A refused logging operation, e.g. `run_dir_not_empty`, `study_id_not_hashed`,
    `writer_closed`, `vocabulary_mismatch`."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class RunLogError(ValueError):
    """A run directory that cannot be read: `manifest_missing`, `manifest_invalid`,
    `line_invalid`, `schema_unsupported`. `file` and `line` (1-based) locate the problem."""

    def __init__(self, code: str, message: str, *, file: str, line: int | None = None) -> None:
        where = file if line is None else f"{file}:{line}"
        super().__init__(f"{code}: {where}: {message}")
        self.code = code
        self.message = message
        self.file = file
        self.line = line
