"""Stub models for tests and dry runs (decision 0015). Deterministic table lookups; every
evaluator built on one is marked simulated."""

import copy
from collections.abc import Mapping, Sequence
from typing import Any

from chestxpg.evaluation.green import SIGNIFICANT_SECTION
from chestxpg.evaluation.labels import LabelValue
from chestxpg.evaluation.protocol import STUB

# A GREEN output with no errors, in its authors' documented format.
GREEN_NO_ERRORS = (
    f"[{SIGNIFICANT_SECTION}]:\n"
    "(a) False report of a finding in the candidate: 0.\n"
    "(b) Missing a finding present in the reference: 0.\n"
    "(c) Misidentification of a finding's anatomic location/position: 0.\n"
    "(d) Misassessment of the severity of a finding: 0.\n"
    "(e) Mentioning a comparison that isn't in the reference: 0.\n"
    "(f) Omitting a comparison detailing a change from a prior study: 0.\n"
)


class StubCheXbertModel:
    """Labels a listed text as listed and any other text blank on every label."""

    description = STUB

    def __init__(self, table: Mapping[str, Mapping[str, Any]], labels: Sequence[str]) -> None:
        self._table = {text: dict(values) for text, values in table.items()}
        self._labels = tuple(labels)

    def label(self, texts: Sequence[str]) -> list[dict[str, LabelValue]]:
        return [
            {k: LabelValue(v) for k, v in self._table[t].items()}
            if t in self._table
            else dict.fromkeys(self._labels, LabelValue.BLANK)
            for t in texts
        ]


class StubRadGraphModel:
    """Annotates a listed text as listed and any other text with no entities."""

    description = STUB

    def __init__(self, table: Mapping[str, Mapping[str, Any]]) -> None:
        self._table = copy.deepcopy(dict(table))

    def annotate(self, texts: Sequence[str]) -> list[dict[str, Any]]:
        return [copy.deepcopy(dict(self._table.get(t, {"entities": {}}))) for t in texts]


class StubGreenModel:
    """Returns the listed output for a (reference, candidate) pair, else `default`."""

    description = STUB

    def __init__(
        self, table: Mapping[tuple[str, str], str], default: str = GREEN_NO_ERRORS
    ) -> None:
        self._table = dict(table)
        self._default = default

    def judge(self, pairs: Sequence[tuple[str, str]]) -> list[str]:
        return [self._table.get(pair, self._default) for pair in pairs]
