"""Errors of the condition language (decision 0006)."""


class ConditionError(ValueError):
    """A condition that cannot be parsed or evaluated.

    `code` names the problem (e.g. `concept_not_active`, `budget_unresolved`); `col` is the
    1-based column in the source text, when known.
    """

    def __init__(self, code: str, message: str, col: int | None = None) -> None:
        where = f" (column {col})" if col is not None else ""
        super().__init__(f"{code}: {message}{where}")
        self.code = code
        self.message = message
        self.col = col
