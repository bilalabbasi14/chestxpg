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
    SIDE_NOT_ALLOWED = "side_not_allowed"  # side the region (or crop) does not allow
    ATTRIBUTE_INVALID = "attribute_invalid"  # an item value outside its schema (0010)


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


def yes_no_side(
    vocab: Vocabulary, region: str, concept: str, *, crop_side: Side | None = None
) -> Side:
    """The side a yes/no answer carries (yes/no questions ask no side): the region's or
    the crop's single side if it fixes one, else `n/a` (decision 0005 amendment)."""
    allowed = vocab.allowed_sides(region, concept, crop_side=crop_side)
    return Side(allowed[0]) if len(allowed) == 1 else Side.NA


def _drop_reason(
    answer: ParsedAnswer,
    sets: dict[str, QuestionSet],
    vocab: Vocabulary,
    crop_side: Side | None,
) -> DropReason | None:
    """Why an answer may not be recorded, or None. `absent` needs an explicit yes/no
    question for that concept in that region (spec §4.5, D3, D12; R1). The side must be
    one the region (or crop) allows: a wrong side could form a false bilateral pair."""
    question_set = sets.get(answer.region)
    if question_set is None:
        return DropReason.REGION_NOT_COVERED
    asked = question_set.yes_no_concepts if answer.from_yes_no else question_set.finding_concepts
    if answer.concept not in asked:
        return DropReason.CONCEPT_NOT_IN_SET
    if answer.assertion is Assertion.ABSENT and not answer.from_yes_no:
        return DropReason.ABSENT_NOT_ASKED
    if answer.from_yes_no:
        side_ok = answer.side is yes_no_side(
            vocab, answer.region, answer.concept, crop_side=crop_side
        )
    else:
        allowed = vocab.allowed_sides(answer.region, answer.concept, crop_side=crop_side)
        side_ok = answer.side.value in allowed
    return None if side_ok else DropReason.SIDE_NOT_ALLOWED


def record_region_answer(
    state: State,
    node_id: str,
    covers: Sequence[str],
    question_sets: Sequence[QuestionSet],
    parsed_entries: Sequence[ParsedAnswer],
    call_id: str,
    *,
    input: str,
    vocab: Vocabulary,
    crop_side: Side | None = None,
) -> RecordResult:
    """Record one ASSESS_REGION call's parsed answers.

    Each covered region becomes `assessed` (S6: assessed wins on a re-read) and its own
    question set is added to `queried_concepts` and removed from `not_assessed_concepts`.
    Answers that are not licensed by the region's question set are dropped and returned
    in `dropped`; `absent` is kept only for an explicit yes/no question (R1). A findings
    answer's side must be in `vocab.allowed_sides` (for a side-crop read, pass
    `crop_side`); a yes/no answer's side must be `yes_no_side`.
    """
    sets = _sets_by_region(state, covers, question_sets)
    for region in sets:
        vocab.allowed_sides(region, OTHER_CONCEPT_ID, crop_side=crop_side)  # checks the crop
    entries: list[EvidenceEntry] = []
    dropped: list[DroppedAnswer] = []
    for index, answer in enumerate(parsed_entries):
        reason = _drop_reason(answer, sets, vocab, crop_side)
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


def merge_bilateral(state: State, *, vocab: Vocabulary) -> State:
    """R6 (spec §4.5 rule 5): one bilateral entry for a concept recorded present_* on the
    right and on the left; both source entries stay in the evidence.

    Scope (vocab R6: "both lung nodes, or both pleural-side nodes"): only entries whose
    side was fixed by the read are merged, i.e. the region allows that single side for
    the concept (`vocab.allowed_sides`). Right + left FRACTURE or SUPPORT_DEVICE are two
    findings, never one bilateral one. Pleural-side nodes on side crops are not merged
    yet: an entry does not record its crop side (decision 0005 amendment).

    Pairs are found by side, never by region name: exactly one right and one left
    present_* entry, both side-fixed, and no bilateral entry for the concept yet (S4);
    otherwise the entries are left for the verifier. `OTHER` is never merged (free text
    is not one concept). Running it again adds nothing.
    """
    merged: list[EvidenceEntry] = []
    for concept in dict.fromkeys(e.concept for e in state.evidence):
        if concept == OTHER_CONCEPT_ID:
            continue
        entries = [e for e in state.evidence if e.concept == concept]
        if any(e.side is Side.BILATERAL for e in entries):
            continue
        sided = [
            e
            for e in entries
            if e.assertion in PRESENT_ASSERTIONS and e.side in (Side.RIGHT, Side.LEFT)
        ]
        if not all(_side_fixed_by_read(vocab, e) for e in sided):
            continue
        rights = [e for e in sided if e.side is Side.RIGHT]
        lefts = [e for e in sided if e.side is Side.LEFT]
        if len(rights) == 1 and len(lefts) == 1:
            merged.append(_bilateral_entry(rights[0], lefts[0]))

    new = state.model_copy(deep=True)
    new.evidence = [*new.evidence, *merged]
    return new


def _side_fixed_by_read(vocab: Vocabulary, e: EvidenceEntry) -> bool:
    """The entry's region allows only the entry's side for its concept (lungs). Entries
    the vocabulary cannot place are never treated as side-fixed."""
    try:
        return vocab.allowed_sides(e.region, e.concept) == [e.side.value]
    except (KeyError, ValueError):
        return False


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


def derive_study_normal(state: State, *, vocab: Vocabulary) -> StudyNormal:
    """D5 (spec §4.5 rule 4). `false` if any entry is present_* or indeterminate, even
    with a region not_assessed or pending (S2: a known finding already makes the study
    not normal); else `undetermined` if a vocabulary region is missing from the state, any
    region is not_assessed or still pending (S6), or any pertinent-negative question is
    unanswered (0005 amendment: an empty reply must not make the study normal); else
    `true`."""
    if any(e.assertion is not Assertion.ABSENT for e in state.evidence):
        return StudyNormal.FALSE
    if not set(vocab.region_ids()) <= state.regions.keys():
        return StudyNormal.UNDETERMINED
    if any(r.status is not RegionStatus.ASSESSED for r in state.regions.values()):
        return StudyNormal.UNDETERMINED
    if unanswered_pertinent_negatives(state, vocab):
        return StudyNormal.UNDETERMINED
    return StudyNormal.TRUE


def unanswered_pertinent_negatives(state: State, vocab: Vocabulary) -> dict[str, list[str]]:
    """Per assessed region, the yes/no (pertinent-negative) questions of its vocabulary
    question set that were not queried there, or got no entry (any assertion, findings
    list or yes/no). Regions without any are left out; vocabulary order.

    A process measure for tracing (hollow coverage, spec §16) and an input to D5.
    """
    unanswered: dict[str, list[str]] = {}
    for region in vocab.region_ids():
        region_state = state.regions.get(region)
        if region_state is None or region_state.status is not RegionStatus.ASSESSED:
            continue
        recorded = {e.concept for e in state.evidence if e.region == region}
        missing = [
            concept
            for concept in vocab.question_set(region).yes_no_concepts
            if concept_query_status(state, region, concept) is not ConceptQueryStatus.QUERIED
            or concept not in recorded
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


class StatedNegative(BaseModel):
    """A pertinent negative the writer may state once, citing every asker's absent entry."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    concept: str
    entry_ids: list[str]


def stateable_negatives(state: State, vocab: Vocabulary) -> list[StatedNegative]:
    """The writer negative rule (decision 0005 Consequences; 0010): the unsided "No
    {display}." for a pertinent-negative concept only if EVERY region whose yes/no list
    includes it is in the state, assessed, not quality-flagged, and answered `absent`
    (a writable negative), and NO entry for the concept anywhere is `present_*` or
    `indeterminate`. Once per concept, vocabulary order."""
    writable = writable_negatives(state, vocab)
    flagged = set(state.quality.flags)
    out: list[StatedNegative] = []
    for concept in vocab.active_concept_ids():
        askers = [r for r in vocab.region_ids() if concept in vocab.question_set(r).yes_no_concepts]
        if not askers or flagged & set(askers):
            continue
        if any(
            e.concept == concept and e.assertion is not Assertion.ABSENT for e in state.evidence
        ):
            continue
        absents = [e for e in writable if e.concept == concept]
        if all(any(e.region == r for e in absents) for r in askers):
            out.append(StatedNegative(concept=concept, entry_ids=[e.entry_id for e in absents]))
    return out
