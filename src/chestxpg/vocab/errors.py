"""Vocabulary validation errors (spec §12.3 "Vocabulary tooling")."""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class VocabularyProblem:
    """One failed vocabulary check: a stable `code` and a message naming the offending item."""

    code: str
    message: str


class VocabularyError(ValueError):
    """A vocabulary file failed validation. `problems` lists every failed check."""

    def __init__(self, problems: Sequence[VocabularyProblem]) -> None:
        self.problems: tuple[VocabularyProblem, ...] = tuple(problems)
        lines = [f"{p.code}: {p.message}" for p in self.problems]
        super().__init__("invalid vocabulary:\n" + "\n".join(lines))
