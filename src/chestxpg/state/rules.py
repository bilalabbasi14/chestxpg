"""Evidence-record rules (spec §4.1, §4.5 hard rules 1-6, §5.2, §5.3; vocab R1, R2, R6; D5).

Every function returns a new `State` (or a value) and leaves its input unchanged. Entries
are only ever built through the `EvidenceEntry` constructor or `EvidenceEntry.replace()`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from chestxpg.enums import (
    Assertion,
    ConceptQueryStatus,
    FailureCode,
    RegionStatus,
    Side,
    Zone,
)
from chestxpg.state.models import EvidenceEntry, RegionState, State, StudyNormal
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


# Failures that make a region not_assessed (spec §5.2: unparsable after retry; refusal/empty).
NOT_ASSESSED_REASONS = frozenset({FailureCode.PARSE_FAIL, FailureCode.REFUSED})


def concept_query_status(state: State, region: str, concept: str) -> ConceptQueryStatus:
    """A concept's query status in a region. Raises `KeyError` for a region not in state."""
    region_state = state.regions[region]
    if concept in region_state.not_assessed_concepts:
        return ConceptQueryStatus.NOT_ASSESSED
    if concept in region_state.queried_concepts:
        return ConceptQueryStatus.QUERIED
    return ConceptQueryStatus.NOT_QUERIED


def _union(first: Sequence[str], second: Sequence[str]) -> list[str]:
    return list(dict.fromkeys([*first, *second]))


def _sets_by_region(
    state: State, covers: Sequence[str], question_sets: Sequence[QuestionSet]
) -> dict[str, QuestionSet]:
    """One question set per covered region, in `covers` order; regions must be in state."""
    regions = list(covers)
    if not regions or len(set(regions)) != len(regions):
        raise ValueError(f"covers must list distinct regions, got {regions}")
    if [qs.region for qs in question_sets] != regions:
        raise ValueError(
            f"question_sets {[qs.region for qs in question_sets]} do not match covers {regions}"
        )
    for region in regions:
        if region not in state.regions:
            raise KeyError(region)
    return {qs.region: qs for qs in question_sets}


def _drop_reason(answer: ParsedAnswer, sets: dict[str, QuestionSet]) -> DropReason | None:
    """Why an answer may not be recorded, or None. `absent` needs an explicit yes/no
    question for that concept in that region (spec §4.5, D3, D12; R1)."""
    question_set = sets.get(answer.region)
    if question_set is None:
        return DropReason.REGION_NOT_COVERED
    asked = question_set.yes_no_concepts if answer.from_yes_no else question_set.finding_concepts
    if answer.concept not in asked:
        return DropReason.CONCEPT_NOT_IN_SET
    if answer.assertion is Assertion.ABSENT and not answer.from_yes_no:
        return DropReason.ABSENT_NOT_ASKED
    return None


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
    """Record one ASSESS_REGION call's parsed answers.

    Each covered region becomes `assessed` (S6: assessed wins on a re-read) and its own
    question set is added to `queried_concepts` and removed from `not_assessed_concepts`.
    Answers that are not licensed by the region's question set are dropped and returned
    in `dropped`; `absent` is kept only for an explicit yes/no question (R1).
    """
    sets = _sets_by_region(state, covers, question_sets)
    entries: list[EvidenceEntry] = []
    dropped: list[DroppedAnswer] = []
    for index, answer in enumerate(parsed_entries):
        reason = _drop_reason(answer, sets)
        if reason is not None:
            dropped.append(DroppedAnswer(answer=answer, reason=reason))
            continue
        entries.append(
            EvidenceEntry(
                entry_id=f"{call_id}:{index}",
                concept=answer.concept,
                other_text=answer.other_text,
                assertion=answer.assertion,
                side=answer.side,
                zone=answer.zone,
                severity=answer.severity,
                region=answer.region,
                source_node=node_id,
                input=input,
                call_id=call_id,
            )
        )

    new = state.model_copy(deep=True)
    regions = dict(new.regions)
    for region, question_set in sets.items():
        old = regions[region]
        asked = question_set.finding_concepts
        regions[region] = RegionState(
            status=RegionStatus.ASSESSED,
            n_calls=old.n_calls,
            queried_concepts=_union(old.queried_concepts, asked),
            not_assessed_concepts=[c for c in old.not_assessed_concepts if c not in asked],
        )
    new.regions = regions
    new.evidence = [*new.evidence, *entries]
    return RecordResult(state=new, dropped=dropped)


def mark_not_assessed(
    state: State,
    covers: Sequence[str],
    question_sets: Sequence[QuestionSet],
    reason: FailureCode,
) -> State:
    """Mark the covered regions' question-set concepts `not_assessed` after a failed call.

    A region not yet assessed becomes `not_assessed`. A region already assessed stays
    assessed and gains only its unqueried concepts (S6). No evidence is added or removed,
    so an explicit `absent` from an earlier read is kept. `reason` is checked, not stored:
    the executor logs it.
    """
    if reason not in NOT_ASSESSED_REASONS:
        raise ValueError(f"reason must be parse_fail or refused (spec §5.2), not {reason}")
    sets = _sets_by_region(state, covers, question_sets)

    new = state.model_copy(deep=True)
    regions = dict(new.regions)
    for region, question_set in sets.items():
        old = regions[region]
        unqueried = [c for c in question_set.finding_concepts if c not in old.queried_concepts]
        status = (
            RegionStatus.ASSESSED
            if old.status is RegionStatus.ASSESSED
            else RegionStatus.NOT_ASSESSED
        )
        regions[region] = RegionState(
            status=status,
            n_calls=old.n_calls,
            queried_concepts=list(old.queried_concepts),
            not_assessed_concepts=_union(old.not_assessed_concepts, unqueried),
        )
    new.regions = regions
    return new


def merge_bilateral(state: State) -> State:
    raise NotImplementedError


def derive_study_normal(state: State) -> StudyNormal:
    raise NotImplementedError


def writable_negatives(state: State, vocab: Vocabulary) -> list[EvidenceEntry]:
    """Entries the writer may state as negatives (spec §4.5 rule 3, R3): `absent`, a
    pertinent-negative concept, queried in an assessed region. Evidence order."""
    return [
        e
        for e in state.evidence
        if e.assertion is Assertion.ABSENT
        and vocab.concept(e.concept).pertinent_negative
        and concept_query_status(state, e.region, e.concept) is ConceptQueryStatus.QUERIED
        and state.regions[e.region].status is RegionStatus.ASSESSED
    ]
