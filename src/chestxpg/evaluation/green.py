"""GREEN significant-error counts (spec v0.7 §10.1, §11.3; decision 0015).

The outcome is the count of clinically significant errors in the categories the vocabulary
uses ((a)-(d)); (e) and (f) are left out, and the GREEN ratio is not used.

The output format is the one GREEN's authors document in their prompt template and parse in
their code (StanfordAIMI GREEN, `green_score/green.py`, `parse_error_counts`), followed here:
- the section is the text after "[Clinically Significant Errors]:" up to the first blank line
  or the end;
- a section starting with "No" has no errors;
- category lines are "(a) <error type>: <count>. <errors>", or numbered "(1)"-"(6)" when no
  lettered line exists; the count is the number after ": " and before ".".
Where their code gives 0 without saying so, this parser records it: a missing section makes
the output unparsed (their `for_reward` behaviour) instead of zero errors, and a category
without a readable count is counted 0 (as theirs) and listed in `missing`.
"""

import re
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict

from chestxpg.evaluation.checkpoints import CheckpointPin
from chestxpg.evaluation.errors import EvaluationError
from chestxpg.evaluation.protocol import EvaluatorInfo, ModelDescription, ReportPair, StudyScore
from chestxpg.vocab.vocabulary import Vocabulary

GREEN_NAME = "green"
GREEN_VERSION = "0.1.0"
GREEN_EVALUATOR = "green"  # the vocabulary's key for GREEN's tables

# GREEN's output format (its authors' template and parser).
SIGNIFICANT_SECTION = "Clinically Significant Errors"
CATEGORIES = ("a", "b", "c", "d", "e", "f")
_SECTION = re.compile(rf"\[{re.escape(SIGNIFICANT_SECTION)}\]:\s*(.*?)(?:\n\s*\n|\Z)", re.DOTALL)
_LETTERED = re.compile(r"\([a-f]\) .*")
_NUMBERED = re.compile(r"\([1-6]\) .*")
_COUNT = re.compile(r"(?<=: )\b\d+\b(?=\.)")

# Measures besides the used categories' counts.
TOTAL = "significant_errors"
UNPARSED = "unparsed"
MISSING = "missing_categories"


class _GreenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GreenParse(_GreenModel):
    section_found: bool
    no_errors_stated: bool = False  # the section starts with "No"
    counts: dict[str, int] | None  # every category (a)-(f); None if the section is missing
    missing: tuple[str, ...] = ()  # categories without a readable count (counted 0)


def parse_green_output(text: str) -> GreenParse:
    """The significant-error counts of one GREEN output, by its authors' rules (module doc)."""
    found = _SECTION.search(text)
    if found is None:
        return GreenParse(section_found=False, counts=None)
    body = found.group(1)
    if body.startswith("No"):
        return GreenParse(
            section_found=True, no_errors_stated=True, counts=dict.fromkeys(CATEGORIES, 0)
        )
    lines = sorted(_LETTERED.findall(body))
    prefixes = [f"({c}) " for c in CATEGORIES]
    if not lines:
        lines = sorted(_NUMBERED.findall(body))
        prefixes = [f"({n}) " for n in range(1, len(CATEGORIES) + 1)]
    counts = dict.fromkeys(CATEGORIES, 0)
    read: set[str] = set()
    for category, prefix in zip(CATEGORIES, prefixes, strict=True):
        for line in lines:  # as the authors' loop: the last readable line of a category wins
            if line.startswith(prefix) and (count := _COUNT.findall(line)):
                counts[category] = int(count[0])
                read.add(category)
    missing = tuple(c for c in CATEGORIES if c not in read)
    return GreenParse(section_found=True, counts=counts, missing=missing)


class GreenCategories(_GreenModel):
    """The categories counted (letter -> measure name) and left out, from the vocabulary's
    `evaluator_mappings.green` block."""

    used: dict[str, str]
    excluded: dict[str, str]

    @classmethod
    def from_vocabulary(cls, vocabulary: Vocabulary) -> "GreenCategories":
        where = f"evaluator_mappings.{GREEN_EVALUATOR}"
        try:
            block = vocabulary.evaluator_mapping(GREEN_EVALUATOR)
        except KeyError:
            raise EvaluationError(f"the vocabulary has no {where} block") from None
        tables: dict[str, dict[str, str]] = {}
        for key in ("categories_used", "categories_excluded"):
            value = block.get(key)
            if not isinstance(value, Mapping):
                raise EvaluationError(f"{where} has no {key} mapping")
            tables[key] = {str(k): str(v) for k, v in value.items()}
        used, excluded = tables["categories_used"], tables["categories_excluded"]
        unknown = sorted((used.keys() | excluded.keys()) - set(CATEGORIES))
        if unknown:
            raise EvaluationError(f"{where} names unknown categories {unknown}")
        both = sorted(used.keys() & excluded.keys())
        if both:
            raise EvaluationError(f"{where} both uses and excludes categories {both}")
        if used.keys() | excluded.keys() != set(CATEGORIES):
            raise EvaluationError(f"{where} must list every category {list(CATEGORIES)} once")
        names = list(used.values())
        if len(set(names)) != len(names) or set(names) & {TOTAL, UNPARSED, MISSING}:
            raise EvaluationError(
                f"{where}.categories_used: measure names must be distinct and not one of "
                f"{[TOTAL, UNPARSED, MISSING]}"
            )
        return cls(used=used, excluded=excluded)


class GreenModel(Protocol):
    @property
    def description(self) -> ModelDescription: ...

    def judge(self, pairs: Sequence[tuple[str, str]]) -> Sequence[str]:
        """One raw output per (reference, candidate) pair, in order."""
        ...


class GreenEvaluator:
    """Measures: each used category's count under its vocabulary name, `significant_errors`
    (their sum), `unparsed` (1 if the output has no significant-error section, when every count
    is None) and `missing_categories` (used categories without a readable count)."""

    def __init__(
        self,
        model: GreenModel,
        categories: GreenCategories,
        *,
        checkpoint: CheckpointPin | None = None,
    ) -> None:
        self._model = model
        self._categories = categories
        self._checkpoint = checkpoint

    @property
    def info(self) -> EvaluatorInfo:
        return EvaluatorInfo(
            name=GREEN_NAME,
            version=GREEN_VERSION,
            checkpoint=self._checkpoint,
            simulated=self._model.description.simulated,
            model=self._model.description,
        )

    def score(self, pairs: Sequence[ReportPair]) -> list[StudyScore]:
        unique = list(dict.fromkeys((p.reference, p.generated) for p in pairs))
        if not unique:
            return []
        outputs = list(self._model.judge(unique))
        if len(outputs) != len(unique):
            raise EvaluationError(
                f"GREEN returned {len(outputs)} outputs for {len(unique)} report pairs"
            )
        parsed = {pair: parse_green_output(out) for pair, out in zip(unique, outputs, strict=True)}
        info = self.info
        return [
            StudyScore.of(info, p.study_hash, self._measures(parsed[(p.reference, p.generated)]))
            for p in pairs
        ]

    def _measures(self, parse: GreenParse) -> dict[str, Any]:
        used = self._categories.used
        if parse.counts is None:
            return {**dict.fromkeys(used.values()), TOTAL: None, UNPARSED: 1, MISSING: None}
        counts = {name: parse.counts[letter] for letter, name in used.items()}
        return {
            **counts,
            TOTAL: sum(counts.values()),
            UNPARSED: 0,
            MISSING: sum(letter in parse.missing for letter in used),
        }
