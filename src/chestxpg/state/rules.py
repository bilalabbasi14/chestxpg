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
from chestxpg.state.models import (
    OTHER_CONCEPT_ID,
    EvidenceEntry,
    RegionState,
    State,
    StudyNormal,
)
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


# present_* assertions, most certain first: a merge takes the less certain of the two (S1).
PRESENT_ASSERTIONS = (Assertion.PRESENT_DEFINITE, Assertion.PRESENT_PROBABLE)

# Severity placeholder (spec §4.1: "n/a until a scale is approved", D13).
SEVERITY_NA = "n/a"


def merge_bilateral(state: State) -> State:
    """R6 (spec §4.5 rule 5): one bilateral entry for a concept recorded present_* on the
    right and on the left; both source entries stay in the evidence.

    Pairs are found by side, never by region name: exactly one right and one left
    present_* entry, and no bilateral entry for the concept yet (S4); otherwise the
    entries are left for the verifier. `OTHER` is never merged (free text is not one
    concept). Running it again adds nothing.
    """
    merged: list[EvidenceEntry] = []
    for concept in dict.fromkeys(e.concept for e in state.evidence):
        if concept == OTHER_CONCEPT_ID:
            continue
        entries = [e for e in state.evidence if e.concept == concept]
        if any(e.side is Side.BILATERAL for e in entries):
            continue
        present = [e for e in entries if e.assertion in PRESENT_ASSERTIONS]
        rights = [e for e in present if e.side is Side.RIGHT]
        lefts = [e for e in present if e.side is Side.LEFT]
        if len(rights) == 1 and len(lefts) == 1:
            merged.append(_bilateral_entry(rights[0], lefts[0]))

    new = state.model_copy(deep=True)
    new.evidence = [*new.evidence, *merged]
    return new


def _shared_or_joined(right: str, left: str) -> str:
    return right if right == left else f"{right}+{left}"


def _bilateral_entry(right: EvidenceEntry, left: EvidenceEntry) -> EvidenceEntry:
    """The merged entry (S3). Its `region` is the right-side source's region and must
    never be used for attribution: attribution goes through `derived_from` to the source
    entries (spec §7.2, D10). Its zone is `n/a` when the sides disagree, even where the
    concept's zone list has no `n/a`: those lists constrain VLM output, and a derived
    entry is not VLM output."""
    assertion = max(right.assertion, left.assertion, key=PRESENT_ASSERTIONS.index)
    return EvidenceEntry(
        entry_id=f"merge:{right.entry_id}+{left.entry_id}",
        concept=right.concept,
        assertion=assertion,
        side=Side.BILATERAL,
        zone=right.zone if right.zone == left.zone else Zone.NA,
        severity=right.severity if right.severity == left.severity else SEVERITY_NA,
        region=right.region,
        source_node=_shared_or_joined(right.source_node, left.source_node),
        input=_shared_or_joined(right.input, left.input),
        derived_from=[right.entry_id, left.entry_id],
        support=[*right.support, *left.support],
    )


def derive_study_normal(state: State, *, vocab: Vocabulary | None = None) -> StudyNormal:
    """D5 (spec §4.5 rule 4). `false` if any entry is present_* or indeterminate, even
    with a region not_assessed or pending (S2: a known finding already makes the study
    not normal); else `undetermined` if any region is not_assessed or still pending (S6),
    or, given `vocab`, if any asked pertinent-negative question has no answer (0005
    amendment: an empty reply must not make the study normal); else `true`."""
    if any(e.assertion is not Assertion.ABSENT for e in state.evidence):
        return StudyNormal.FALSE
    if any(r.status is not RegionStatus.ASSESSED for r in state.regions.values()):
        return StudyNormal.UNDETERMINED
    if vocab is not None and unanswered_pertinent_negatives(state, vocab):
        return StudyNormal.UNDETERMINED
    return StudyNormal.TRUE


def unanswered_pertinent_negatives(state: State, vocab: Vocabulary) -> dict[str, list[str]]:
    """Per assessed region, the pertinent-negative concepts it queried but recorded no
    entry for (any assertion, findings list or yes/no). Regions without any are left out.

    A process measure for tracing (hollow coverage, spec §16) and an input to D5.
    """
    unanswered: dict[str, list[str]] = {}
    for region, region_state in state.regions.items():
        if region_state.status is not RegionStatus.ASSESSED:
            continue
        recorded = {e.concept for e in state.evidence if e.region == region}
        missing = [
            concept
            for concept in region_state.queried_concepts
            if concept_query_status(state, region, concept) is ConceptQueryStatus.QUERIED
            and concept not in recorded
            and vocab.concept(concept).pertinent_negative
        ]
        if missing:
            unanswered[region] = missing
    return unanswered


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
