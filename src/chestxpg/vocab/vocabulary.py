"""Vocabulary interface (spec §4.5, §3.2 question sets, §12.3 vocabulary tooling)."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.enums import ConceptKind, ConceptStatus, Side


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


class MergedQuestionSet(_VocabModel):
    """Union of the question sets of the regions a merged node covers (spec §3.2)."""

    regions: list[str]
    finding_concepts: list[str]  # union of the regions' findings lists, no duplicates
    yes_no_concepts: list[str]  # union of the regions' yes/no concepts, no duplicates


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

    def merged_question_set(self, covers: Sequence[str]) -> MergedQuestionSet:
        raise NotImplementedError

    def region_output_schema(
        self, covers: Sequence[str], *, crop_side: Side | None = None
    ) -> dict[str, Any]:
        """JSON schema for an ASSESS_REGION node's output over the union of `covers`.

        With `crop_side`, the side-crop variant: `side` is restricted to the crop's side.
        """
        raise NotImplementedError

    def inverse_map(self, evaluator: str) -> dict[str, list[str]]:
        """Evaluator label -> concept IDs (spec §7.2), as listed in the file."""
        raise NotImplementedError


def load_vocabulary(path: Path) -> Vocabulary:
    raise NotImplementedError
