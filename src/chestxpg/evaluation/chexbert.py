"""CheXbert labeler adapter and the gate evaluator (spec v0.7 §7.5, §10.3; S02 §3.1;
decision 0015).

The model maps each text to the labeler's labels, each blank, positive, negative or uncertain.
The labeler sends each distinct text once per batch and checks every output.

The real model (`adapters.load_chexbert_model`) follows CheXbert's own code
(stanfordmlgroup/CheXbert: `bert_labeler`, `bert_tokenizer`, `label.py`). Its torch-free parts
are here: the output heads and class encoding, read from a configuration file so that no label
is written in code (hard rule 1); the report normalisation; the 512-token rule.
"""

import hashlib
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from chestxpg.evaluation.checkpoints import CheckpointPin
from chestxpg.evaluation.errors import EvaluationError
from chestxpg.evaluation.gate import GateErrorKind, GateScore, score_gate
from chestxpg.evaluation.labels import GATE_RULE, LabelTables, LabelValue
from chestxpg.evaluation.protocol import (
    EvaluatorInfo,
    ModelDescription,
    ReportPair,
    StudyScore,
    distinct,
)

CHEXBERT_NAME = "chexbert"
CHEXBERT_VERSION = "0.1.0"
FAMILY_SUFFIX = "_families"
_WHITESPACE = re.compile(r"\s+")


class CheXbertModel(Protocol):
    @property
    def description(self) -> ModelDescription: ...

    def label(self, texts: Sequence[str]) -> Sequence[Mapping[str, Any]]:
        """One output per text, in order: label -> value."""
        ...


# ---------------------------------------------------------------------------
# the heads file and CheXbert's input rules
# ---------------------------------------------------------------------------


class CheXbertHead(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str
    classes: int = Field(ge=2)


class CheXbertHeads(BaseModel):
    """The model's output heads in order, the class index -> value encoding, the token limit
    and the batch size. Build with `from_file`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: str
    classes: tuple[LabelValue, ...]
    heads: tuple[CheXbertHead, ...]
    max_tokens: int = Field(ge=2)
    batch_size: int = Field(ge=1)
    sha256: str  # of the file

    @classmethod
    def from_file(cls, path: Path, tables: LabelTables) -> "CheXbertHeads":
        """Read and check the file: one head per label of the vocabulary's labeler, each with
        no more classes than the encoding has values, each value once. Raises
        `EvaluationError` naming the field at fault, never the path."""
        try:
            raw = path.read_bytes()
            data = yaml.safe_load(raw)
        except OSError:
            raise EvaluationError("the CheXbert heads file cannot be read") from None
        except yaml.YAMLError:
            raise EvaluationError("the CheXbert heads file is not YAML") from None
        if not isinstance(data, dict):
            raise EvaluationError("the CheXbert heads file is not a mapping")
        values = data.get("classes")
        if isinstance(values, list):
            unknown = [v for v in values if v not in [x.value for x in LabelValue]]
            if unknown:
                raise EvaluationError(f"CheXbert heads: classes {unknown} are not label values")
            if len(set(values)) != len(values):
                raise EvaluationError("CheXbert heads: each class value must appear once")
        try:
            heads = cls.model_validate({**data, "sha256": hashlib.sha256(raw).hexdigest()})
        except ValidationError as error:
            fields = sorted({str(e["loc"][0]) for e in error.errors() if e["loc"]})
            raise EvaluationError(f"CheXbert heads: invalid {', '.join(fields)}") from None
        labels = [h.label for h in heads.heads]
        repeated = sorted({label for label in labels if labels.count(label) > 1})
        missing = [label for label in tables.all_labels if label not in labels]
        unknown_labels = [label for label in labels if label not in tables.all_labels]
        too_many = [h.label for h in heads.heads if h.classes > len(heads.classes)]
        for problem, names in (
            ("repeats", repeated),
            ("has labels the vocabulary does not have:", unknown_labels),
            ("lacks", missing),
            ("has more classes than values for", too_many),
        ):
            if names:
                raise EvaluationError(f"the CheXbert heads file {problem} {names}")
        return heads

    def decode(self, indices: Sequence[int]) -> dict[str, LabelValue]:
        """Each head's argmax class index as its label's value."""
        if len(indices) != len(self.heads):
            raise EvaluationError(f"{len(indices)} class indices for {len(self.heads)} heads")
        decoded: dict[str, LabelValue] = {}
        for head, index in zip(self.heads, indices, strict=True):
            if not 0 <= index < head.classes:
                raise EvaluationError(f"class index {index} out of range for {head.label!r}")
            decoded[head.label] = self.classes[index]
        return decoded


def normalise_report(text: str) -> str:
    """As CheXbert's `get_impressions_from_csv`: strip, newlines to spaces, runs of whitespace
    to one space, strip again."""
    return _WHITESPACE.sub(" ", text.strip().replace("\n", " ")).strip()


def truncate_ids(ids: Sequence[int], max_tokens: int, sep_id: int) -> list[int]:
    """As CheXbert's `tokenize`: over `max_tokens` ids, the first `max_tokens - 1` then [SEP]."""
    if len(ids) > max_tokens:
        return [*ids[: max_tokens - 1], sep_id]
    return list(ids)


# ---------------------------------------------------------------------------
# the labeler and the gate evaluator
# ---------------------------------------------------------------------------


class CheXbertLabeler:
    """A model with its tables and pins; every output is checked against the tables."""

    def __init__(
        self,
        model: CheXbertModel,
        tables: LabelTables,
        *,
        checkpoint: CheckpointPin | None = None,
        auxiliary: tuple[CheckpointPin, ...] = (),
        config_sha256: str | None = None,
    ) -> None:
        self._model = model
        self.tables = tables
        self.checkpoint = checkpoint
        self.auxiliary = auxiliary
        self.config_sha256 = config_sha256

    @property
    def description(self) -> ModelDescription:
        return self._model.description

    @property
    def simulated(self) -> bool:
        return self._model.description.simulated

    def label(self, texts: Sequence[str]) -> list[dict[str, LabelValue]]:
        """Each text's labels, in input order; each distinct text goes to the model once, in one
        batch. Raises `EvaluationError` for a wrong number of outputs or an incomplete one."""
        unique = distinct(texts)
        if not unique:
            return []
        outputs = list(self._model.label(unique))
        if len(outputs) != len(unique):
            raise EvaluationError(
                f"the labeler returned {len(outputs)} outputs for {len(unique)} texts"
            )
        checked: dict[str, dict[str, LabelValue]] = {}
        for n, (text, output) in enumerate(zip(unique, outputs, strict=True), start=1):
            try:
                checked[text] = self.tables.check_labels(output)
            except EvaluationError as error:
                raise EvaluationError(f"output {n} of {len(unique)}: {error}") from None
        return [dict(checked[text]) for text in texts]


class CheXbertEvaluator:
    """The gate's error counts per study under every assertion rule in the vocabulary, and
    under the gate rule with the label families collapsed (spec §7.5, §11.6 item 10).

    Measures, per variant: `<variant>.false_findings`, `.missed_findings`, `.errors`, and per
    scored label `<variant>.false_findings.<label>` and `<variant>.missed_findings.<label>`
    (0 or 1). Variants: each rule by name, then `<gate rule>_families`.
    """

    def __init__(self, labeler: CheXbertLabeler) -> None:
        self._labeler = labeler
        tables = labeler.tables
        variants = [(rule, rule, False) for rule in tables.rules]
        if tables.families:
            variants.append((f"{GATE_RULE}{FAMILY_SUFFIX}", GATE_RULE, True))
        self._variants = tuple(variants)

    @property
    def info(self) -> EvaluatorInfo:
        return EvaluatorInfo(
            name=CHEXBERT_NAME,
            version=CHEXBERT_VERSION,
            checkpoint=self._labeler.checkpoint,
            simulated=self._labeler.simulated,
            model=self._labeler.description,
            auxiliary=self._labeler.auxiliary,
            config_sha256=self._labeler.config_sha256,
        )

    @property
    def variants(self) -> tuple[str, ...]:
        return tuple(name for name, _, _ in self._variants)

    def gate_scores(self, pairs: Sequence[ReportPair]) -> list[dict[str, GateScore]]:
        """Per pair, the gate score of every variant, with the per-label outcomes."""
        labelled = self._labeler.label([t for p in pairs for t in (p.generated, p.reference)])
        tables = self._labeler.tables
        return [
            {
                name: score_gate(
                    labelled[2 * n],
                    labelled[2 * n + 1],
                    tables,
                    rule=rule,
                    collapse_families=collapse,
                )
                for name, rule, collapse in self._variants
            }
            for n in range(len(pairs))
        ]

    def score(self, pairs: Sequence[ReportPair]) -> list[StudyScore]:
        info = self.info
        return [
            StudyScore.of(info, pair.study_hash, _measures(scores))
            for pair, scores in zip(pairs, self.gate_scores(pairs), strict=True)
        ]


def _measures(scores: Mapping[str, GateScore]) -> dict[str, int | float | None]:
    measures: dict[str, int | float | None] = {}
    for name, score in scores.items():
        measures[f"{name}.false_findings"] = score.false_findings
        measures[f"{name}.missed_findings"] = score.missed_findings
        measures[f"{name}.errors"] = score.errors
    for name, score in scores.items():
        for outcome in score.outcomes:
            for kind in GateErrorKind:
                key = f"{name}.{kind.value}s.{outcome.label}"
                measures[key] = int(outcome.error is kind)
    return measures
