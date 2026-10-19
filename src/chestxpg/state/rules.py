"""Evidence-record rules (spec §4.1, §4.5 hard rules 1-6, §5.2, §5.3; vocab R1, R2, R6; D5).

Every function returns a new `State` (or a value) and leaves its input unchanged. Entries
are only ever built through the `EvidenceEntry` constructor or `EvidenceEntry.replace()`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from chestxpg.enums import Assertion, ConceptQueryStatus, FailureCode, Side, Zone
from chestxpg.state.models import EvidenceEntry, State, StudyNormal
from chestxpg.vocab import QuestionSet, Vocabulary


class ParsedAnswer(BaseModel):
    """One answer from a validated `region_findings_v2` output (decision 0004).

    `from_yes_no` is true for an answer to an explicit yes/no question; only those may be
    `absent`.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    region: str
    concept: str
    assertion: Assertion
    side: Side
    zone: Zone
    severity: str
    other_text: str | None = None
    from_yes_no: bool = False


class DropReason(StrEnum):
    REGION_NOT_COVERED = "region_not_covered"  # region not in the node's covers
    CONCEPT_NOT_IN_SET = "concept_not_in_set"  # not in that region's findings / yes-no set
    ABSENT_NOT_ASKED = "absent_not_asked"  # `absent` outside an explicit yes/no question


class DroppedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    answer: ParsedAnswer
    reason: DropReason


@dataclass(frozen=True)
class RecordResult:
    state: State
    dropped: list[DroppedAnswer]


def concept_query_status(state: State, region: str, concept: str) -> ConceptQueryStatus:
    raise NotImplementedError


def record_region_answer(
    state: State,
    node_id: str,
    covers: Sequence[str],
    question_sets: Sequence[QuestionSet],
    parsed_entries: Sequence[ParsedAnswer],
    call_id: str,
    *,
    input: str,
) -> RecordResult:
    raise NotImplementedError


def mark_not_assessed(
    state: State,
    covers: Sequence[str],
    question_sets: Sequence[QuestionSet],
    reason: FailureCode,
) -> State:
    raise NotImplementedError


def merge_bilateral(state: State) -> State:
    raise NotImplementedError


def derive_study_normal(state: State) -> StudyNormal:
    raise NotImplementedError


def writable_negatives(state: State, vocab: Vocabulary) -> list[EvidenceEntry]:
    raise NotImplementedError
