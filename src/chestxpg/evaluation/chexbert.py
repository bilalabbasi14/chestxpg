"""CheXbert labeler adapter and the gate evaluator (spec v0.7 §7.5, §10.3; S02 §3.1;
decision 0015).

The model maps each text to the labeler's labels, each blank, positive, negative or uncertain.
Only stubs exist here: a model that loads weights is behind the optional model dependencies
(`adapters`). The labeler sends each distinct text once per batch and checks every output.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from chestxpg.evaluation.checkpoints import CheckpointPin
from chestxpg.evaluation.errors import EvaluationError
from chestxpg.evaluation.gate import GateErrorKind, GateScore, score_gate
from chestxpg.evaluation.labels import GATE_RULE, LabelTables, LabelValue
from chestxpg.evaluation.protocol import EvaluatorInfo, ReportPair, StudyScore, distinct

CHEXBERT_NAME = "chexbert"
CHEXBERT_VERSION = "0.1.0"
FAMILY_SUFFIX = "_families"


class CheXbertModel(Protocol):
    @property
    def simulated(self) -> bool: ...

    def label(self, texts: Sequence[str]) -> Sequence[Mapping[str, Any]]:
        """One output per text, in order: label -> value."""
        ...


class CheXbertLabeler:
    """A model with its tables and checkpoint pin; every output is checked against the tables."""

    def __init__(
        self, model: CheXbertModel, tables: LabelTables, *, checkpoint: CheckpointPin | None = None
    ) -> None:
        self._model = model
        self.tables = tables
        self.checkpoint = checkpoint

    @property
    def simulated(self) -> bool:
        return self._model.simulated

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
