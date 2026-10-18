"""Vocabulary interface (spec §4.5, §3.2 question sets, §12.3 vocabulary tooling)."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.enums import ConceptKind, ConceptStatus


class _VocabModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Concept(_VocabModel):
    id: str
    status: ConceptStatus
    kind: ConceptKind
    display: str | None = None
    owner_region: str | None = None
    secondary_regions: list[str] = Field(default_factory=list)
    pertinent_negative: bool = False
    chexpert_label: str | None = None


class QuestionSet(_VocabModel):
    """A region's generated question set (decision D12)."""

    region: str
    finding_concepts: list[str]  # structured findings list: the region's `asks` + OTHER
    yes_no_concepts: list[str]  # explicit yes/no: `asks` with pertinent_negative true


class Vocabulary:
    """A loaded, validated vocabulary. Build it with `load_vocabulary`."""

    def __init__(self, data: Mapping[str, Any], source_bytes: bytes | None = None) -> None:
        self._data = data
        self._source_bytes = source_bytes  # file bytes the hash is computed over

    @property
    def sha256(self) -> str:
        raise NotImplementedError

    def region_ids(self) -> list[str]:
        raise NotImplementedError

    def concept(self, concept_id: str) -> Concept:
        raise NotImplementedError

    def active_concept_ids(self) -> list[str]:
        raise NotImplementedError

    def question_set(self, region: str) -> QuestionSet:
        raise NotImplementedError

    def region_output_schema(self, covers: Sequence[str]) -> dict[str, Any]:
        """JSON schema for an ASSESS_REGION node's output over the union of `covers`."""
        raise NotImplementedError


def load_vocabulary(path: Path) -> Vocabulary:
    raise NotImplementedError
