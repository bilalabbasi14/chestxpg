"""The Evaluator protocol and its types (spec v0.7 §10; decision 0015).

An evaluator scores generated Findings text against reference Findings text, study by study.
It takes a batch of pairs and returns one score per pair, in input order; the same pairs give
the same scores. Each score carries the evaluator's name, version and checkpoint hash, so that
logged scores say what produced them. Studies are known by their hash only.
"""

from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.evaluation.checkpoints import SHA256_PATTERN, CheckpointPin

# Study hashes have the tracer's form (decisions 0011, 0014): 64 lowercase hex digits.
STUDY_HASH_PATTERN = SHA256_PATTERN


class _ProtocolModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ReportPair(_ProtocolModel):
    study_hash: str = Field(pattern=STUDY_HASH_PATTERN)
    generated: str
    reference: str


class ModelDescription(_ProtocolModel):
    """What ran a model: recorded with every evaluator, since evaluator versions are held
    constant across arms (spec §9.2, §12.4)."""

    simulated: bool  # a stub: its scores are not results
    implementation: str  # e.g. the packages and versions that ran it; "stub"
    device: str | None  # e.g. "cpu", "cuda:0"; None for a stub


STUB = ModelDescription(simulated=True, implementation="stub", device=None)


class EvaluatorInfo(_ProtocolModel):
    name: str
    version: str  # of the scoring code here; changes when a score's definition changes
    checkpoint: CheckpointPin | None  # None for a stub model
    simulated: bool  # a stub model: the scores are not results
    model: ModelDescription = STUB
    auxiliary: tuple[CheckpointPin, ...] = ()  # other pinned files the model needs
    config_sha256: str | None = None  # of a configuration file the model reads


class StudyScore(_ProtocolModel):
    """One study's score by one evaluator. Integer measures are counts; float measures are
    scores; None is a measure the evaluator could not produce for this study."""

    study_hash: str = Field(pattern=STUDY_HASH_PATTERN)
    evaluator: str
    version: str
    checkpoint_sha256: str | None
    simulated: bool
    measures: dict[str, int | float | None]

    @classmethod
    def of(
        cls, info: EvaluatorInfo, study_hash: str, measures: dict[str, int | float | None]
    ) -> "StudyScore":
        return cls(
            study_hash=study_hash,
            evaluator=info.name,
            version=info.version,
            checkpoint_sha256=info.checkpoint.sha256 if info.checkpoint else None,
            simulated=info.simulated,
            measures=measures,
        )


class Evaluator(Protocol):
    @property
    def info(self) -> EvaluatorInfo: ...

    def score(self, pairs: Sequence[ReportPair]) -> list[StudyScore]:
        """One score per pair, in input order; deterministic."""
        ...


def distinct(texts: Sequence[str]) -> list[str]:
    """The distinct texts in first-seen order: a model sees each text once per batch."""
    return list(dict.fromkeys(texts))
