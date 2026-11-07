"""RadGraph F1 as defined in P04 (spec v0.7 §10.2, §10.3; P04 p. 9; decision 0015).

Entities match on exact tokens and entity label; relations match on both endpoint entities
and the relation type; score = mean(entity F1, relation F1). As in P04's reference
implementation (rajpurkarlab/CXR-Report-Metric, `compute_f1`): entities and relations are sets,
tokens are compared as written (no lower-casing), and a precision, recall or F1 whose
denominator is 0 is 0.

The extraction model is a stub here; its output is read in RadGraph's JSON form, one report:
{"entities": {"<id>": {"tokens": str, "label": str, "relations": [[type, "<id>"], ...]}}}.
"""

from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict

from chestxpg.evaluation.checkpoints import CheckpointPin
from chestxpg.evaluation.errors import EvaluationError
from chestxpg.evaluation.protocol import (
    EvaluatorInfo,
    ModelDescription,
    ReportPair,
    StudyScore,
    distinct,
)

RADGRAPH_NAME = "radgraph"
RADGRAPH_VERSION = "0.1.0"


class _GraphModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Entity(_GraphModel):
    tokens: str
    label: str


class Relation(_GraphModel):
    source: Entity
    target: Entity
    type: str


class Annotation(_GraphModel):
    entities: frozenset[Entity]
    relations: frozenset[Relation]


class RadGraphF1(_GraphModel):
    entity_f1: float
    relation_f1: float
    score: float  # mean of the two


def parse_annotation(data: Mapping[str, Any]) -> Annotation:
    """One report's annotation from RadGraph's JSON form; keys other than an entity's
    `tokens`, `label` and `relations` are ignored. Raises `EvaluationError`, naming entity IDs
    only, for a malformed annotation."""
    entities = data.get("entities") if isinstance(data, Mapping) else None
    if not isinstance(entities, Mapping):
        raise EvaluationError("annotation has no 'entities' mapping")
    parsed: dict[str, Entity] = {}
    for entity_id, entity in entities.items():
        if not isinstance(entity, Mapping):
            raise EvaluationError(f"entity {entity_id}: not a mapping")
        for key in ("tokens", "label"):
            if not isinstance(entity.get(key), str):
                raise EvaluationError(f"entity {entity_id}: no {key!r} string")
        parsed[str(entity_id)] = Entity(tokens=entity["tokens"], label=entity["label"])
    relations: set[Relation] = set()
    for entity_id, entity in entities.items():
        raw = entity.get("relations", [])
        if not isinstance(raw, list):
            raise EvaluationError(f"entity {entity_id}: 'relations' is not a list")
        for relation in raw:
            if not (
                isinstance(relation, list | tuple)
                and len(relation) == 2
                and all(isinstance(part, str) for part in relation)
            ):
                raise EvaluationError(f"entity {entity_id}: a relation is not [type, entity id]")
            kind, target = relation
            if target not in parsed:
                raise EvaluationError(f"entity {entity_id}: relation to unknown entity {target}")
            relations.add(Relation(source=parsed[str(entity_id)], target=parsed[target], type=kind))
    return Annotation(entities=frozenset(parsed.values()), relations=frozenset(relations))


def set_f1(reference: AbstractSet[Any], generated: AbstractSet[Any]) -> float:
    """F1 of two sets; 0 wherever a denominator is 0, as P04's reference implementation gives.

    So two empty sets score 0. This is deliberate, for comparability with P04 (researcher
    decision 2026-11-07; decision 0015): a short normal report often has entities and no
    relations, and then scores 0.5 against an identical one.
    """
    true_positives = len(reference & generated)
    precision = true_positives / len(generated) if generated else 0.0
    recall = true_positives / len(reference) if reference else 0.0
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def radgraph_f1(generated: Annotation, reference: Annotation) -> RadGraphF1:
    entity_f1 = set_f1(reference.entities, generated.entities)
    relation_f1 = set_f1(reference.relations, generated.relations)
    return RadGraphF1(
        entity_f1=entity_f1, relation_f1=relation_f1, score=(entity_f1 + relation_f1) / 2
    )


class RadGraphModel(Protocol):
    @property
    def description(self) -> ModelDescription: ...

    def annotate(self, texts: Sequence[str]) -> Sequence[Mapping[str, Any]]:
        """One annotation per text, in order, in RadGraph's JSON form."""
        ...


class RadGraphEvaluator:
    """Measures: `entity_f1`, `relation_f1`, `radgraph_f1` (their mean)."""

    def __init__(
        self,
        model: RadGraphModel,
        *,
        checkpoint: CheckpointPin | None = None,
        auxiliary: tuple[CheckpointPin, ...] = (),
    ) -> None:
        self._model = model
        self._checkpoint = checkpoint
        self._auxiliary = auxiliary

    @property
    def info(self) -> EvaluatorInfo:
        return EvaluatorInfo(
            name=RADGRAPH_NAME,
            version=RADGRAPH_VERSION,
            checkpoint=self._checkpoint,
            simulated=self._model.description.simulated,
            model=self._model.description,
            auxiliary=self._auxiliary,
        )

    def score(self, pairs: Sequence[ReportPair]) -> list[StudyScore]:
        unique = distinct([t for p in pairs for t in (p.generated, p.reference)])
        if not unique:
            return []
        outputs = list(self._model.annotate(unique))
        if len(outputs) != len(unique):
            raise EvaluationError(
                f"the extractor returned {len(outputs)} annotations for {len(unique)} texts"
            )
        parsed: dict[str, Annotation] = {}
        for n, (text, output) in enumerate(zip(unique, outputs, strict=True), start=1):
            try:
                parsed[text] = parse_annotation(output)
            except EvaluationError as error:
                raise EvaluationError(f"annotation {n} of {len(unique)}: {error}") from None
        info = self.info
        scores = []
        for pair in pairs:
            f1 = radgraph_f1(parsed[pair.generated], parsed[pair.reference])
            measures: dict[str, int | float | None] = {
                "entity_f1": f1.entity_f1,
                "relation_f1": f1.relation_f1,
                "radgraph_f1": f1.score,
            }
            scores.append(StudyScore.of(info, pair.study_hash, measures))
        return scores
