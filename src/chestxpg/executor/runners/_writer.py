"""GENERATE_REPORT: the report rendered in code (spec v0.7.3 W-1; §4.5 lexicon, R5; §5.1;
decisions 0005, 0010). The node makes no model call, and the executor's forced template
(§5.2 budget exhaustion) is the same rendering.

`plan_report` is the report the evidence allows, rendered with the vocabulary lexicon:
- findings: present_* and indeterminate entries. A merged entry is written instead of its
  sources; entries of the same (concept, side) from several regions are written once,
  citing all of them, with the less certain assertion. A definite device is written once
  per concept whatever its sides, as the device sentence has no side;
- negatives: `stateable_negatives` (the 0005 writer rule), "No {display}." once per concept;
- limitations: one fixed sentence per not_assessed region.
"No finding" is never written (R5). FINAL_CHECK still checks that each sentence equals the
lexicon rendering of what it cites, which now guards against renderer and evidence bugs.

The sections come in a fixed order (spec v0.7.3 §2.1), a code parameter independent of the
graph's region order, so evolution reordering the region reads (E4) leaves it unchanged:
- findings, grouped by region in the coverage-list order: the vocabulary's region order,
  which is the spec's coverage list (DR-0012 D1) and is recorded in the run manifest. A
  sentence that cites entries from several regions comes under the first of them in that
  order; within a region, sentences keep the order their first entries were recorded in;
- then negatives, in the vocabulary's concept order;
- then limitations, in the coverage-list order.
"""

import re
from collections.abc import Sequence

from chestxpg.enums import Assertion, ConceptKind, Outcome, RegionStatus, Side, Zone
from chestxpg.executor.interface import NodeContext
from chestxpg.state.models import (
    OTHER_CONCEPT_ID,
    UNSIDED_WRITTEN_SEPARATELY,
    Conflict,
    ConflictStatus,
    EvidenceEntry,
    Report,
    ReportSentence,
    ReportSource,
    SentenceKind,
    State,
)
from chestxpg.state.rules import stateable_negatives
from chestxpg.vocab.vocabulary import Vocabulary

# most certain first: a group takes the least certain of its entries (as the S1 merge)
FINDING_ASSERTIONS = (
    Assertion.PRESENT_DEFINITE,
    Assertion.PRESENT_PROBABLE,
    Assertion.INDETERMINATE,
)
SIDE_WORDS = (Side.RIGHT, Side.LEFT, Side.BILATERAL)  # lexicon {side_adj}; midline, n/a -> ""
NO_ZONE = (Zone.NA, Zone.DIFFUSE)  # lexicon: zone phrase omitted when n/a or diffuse
GroupKey = tuple[str, str | None, Side]


def _clean(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text[:1].upper() + text[1:]


def render_finding(
    vocabulary: Vocabulary,
    concept: str,
    assertion: Assertion,
    side: Side,
    zone: Zone,
    other_text: str | None = None,
) -> str:
    """One finding sentence from the lexicon (D14)."""
    lexicon = vocabulary.lexicon()
    side_adj = side.value if side in SIDE_WORDS else ""
    zone_phr = "" if zone in NO_ZONE else lexicon.zone_phrase.format(zone=zone.value)
    if concept == OTHER_CONCEPT_ID:
        # the lexicon ends the sentence, so the text's own full stop goes (decision 0010
        # amendment 2026-11-20); the evidence keeps the text as given
        text = (other_text or "").strip().rstrip(".").rstrip()
        if assertion is Assertion.PRESENT_DEFINITE:
            return _clean(lexicon.other_present.format(side_adj=side_adj, other_text=text))
        phrase = lexicon.assertion_phrases[assertion]
        return _clean(phrase.format(side_adj=side_adj, display=text, zone_phr=""))
    info = vocabulary.concept(concept)
    display = info.display or concept
    # DRAFT(spec§4.5): device subtypes are not modelled; the concept display stands in
    if (
        info.kind is ConceptKind.DEVICE
        and assertion is Assertion.PRESENT_DEFINITE
        and lexicon.device_present
    ):
        return _clean(lexicon.device_present.format(subtype_display=display, side_adj=side_adj))
    phrase = lexicon.assertion_phrases[assertion]
    return _clean(phrase.format(side_adj=side_adj, display=display, zone_phr=zone_phr))


def render_negative(vocabulary: Vocabulary, concept: str) -> str:
    display = vocabulary.concept(concept).display or concept
    return _clean(vocabulary.lexicon().assertion_phrases[Assertion.ABSENT].format(display=display))


def stated_assertion(entries: Sequence[EvidenceEntry]) -> Assertion:
    """The assertion a finding sentence states: the least certain of its entries."""
    return max((e.assertion for e in entries), key=FINDING_ASSERTIONS.index)


def renders_device_sentence(vocabulary: Vocabulary, concept: str, assertion: Assertion) -> bool:
    """A definite device: the lexicon's device sentence, which has no side."""
    if concept == OTHER_CONCEPT_ID or assertion is not Assertion.PRESENT_DEFINITE:
        return False
    return vocabulary.concept(concept).kind is ConceptKind.DEVICE and bool(
        vocabulary.lexicon().device_present
    )


def is_device_sentence(vocabulary: Vocabulary, entries: Sequence[EvidenceEntry]) -> bool:
    """One device sentence for a concept's definite devices on any sides (decision 0010
    amendment 2026-11-19): it cites sided entries, all of which render the device
    sentence."""
    sided = [e for e in entries if e.side is not Side.NA]
    return bool(sided) and all(
        renders_device_sentence(vocabulary, e.concept, e.assertion) for e in sided
    )


def _sided(entries: Sequence[EvidenceEntry]) -> list[EvidenceEntry]:
    return [e for e in entries if e.side is not Side.NA]


def may_join(unsided: EvidenceEntry, sided: Sequence[EvidenceEntry]) -> bool:
    """An unsided entry may join a sided sentence only if it is the same or less certain
    than the assertion that sentence states (so joining never raises the certainty)."""
    return FINDING_ASSERTIONS.index(unsided.assertion) >= FINDING_ASSERTIONS.index(
        stated_assertion(sided)
    )


def finding_groups(state: State, vocabulary: Vocabulary) -> dict[GroupKey, list[EvidenceEntry]]:
    """Writable findings grouped by (concept, OTHER text, side).

    A definite device renders the device sentence, which has no side, so a concept's
    definite devices on every side are one group, keyed side n/a (decision 0010 amendment
    2026-11-19).

    The unsided-joins-sided rule (DRAFT(spec§4.5); decision 0010): an entry with side n/a
    (e.g. a full-image pleura yes/no "present") joins the sided sentences of the same
    concept and OTHER text if it is the same or less certain than the assertion each of
    them states, and either
    - exactly ONE sided sentence of that concept exists, or
    - exactly a right and a left sentence exist: it is cited by both (amendment
      2026-11-19).
    A joined sentence is rendered from its sided entries alone; the unsided entry is cited
    but never changes the text. Otherwise the unsided entry gets its own sentence (side
    n/a; with other unsided entries of the concept, the least certain is stated)."""
    sources = {i for e in state.evidence for i in e.derived_from}
    findings = [
        e for e in state.evidence if e.assertion in FINDING_ASSERTIONS and e.entry_id not in sources
    ]
    groups: dict[GroupKey, list[EvidenceEntry]] = {}
    for e in findings:
        if renders_device_sentence(vocabulary, e.concept, e.assertion):
            groups.setdefault((e.concept, e.other_text, Side.NA), []).append(e)
        elif e.side is not Side.NA:
            groups.setdefault((e.concept, e.other_text, e.side), []).append(e)
    sided_keys = [k for k in groups if k[2] is not Side.NA]
    for e in findings:
        if e.side is not Side.NA or renders_device_sentence(vocabulary, e.concept, e.assertion):
            continue
        same = [k for k in sided_keys if k[:2] == (e.concept, e.other_text)]
        for key in _join_targets(e, same, groups) or [(e.concept, e.other_text, Side.NA)]:
            groups.setdefault(key, []).append(e)
    order = {e.entry_id: i for i, e in enumerate(state.evidence)}
    return dict(sorted(groups.items(), key=lambda kv: min(order[e.entry_id] for e in kv[1])))


def _join_targets(
    unsided: EvidenceEntry, same: list[GroupKey], groups: dict[GroupKey, list[EvidenceEntry]]
) -> list[GroupKey]:
    """The sided sentences an unsided entry joins: the one sided sentence of its concept, or
    a right and a left one; each must state the same or more certainty. Empty: none."""
    sides = {k[2] for k in same}
    one_or_pair = len(same) == 1 or (len(same) == 2 and sides == {Side.RIGHT, Side.LEFT})
    if one_or_pair and all(may_join(unsided, _sided(groups[k])) for k in same):
        return same
    return []


def group_sentence(vocabulary: Vocabulary, key: GroupKey, entries: Sequence[EvidenceEntry]) -> str:
    """Render a finding sentence. A sided sentence renders from its sided entries alone
    (joined unsided entries are cited, not rendered)."""
    concept, other_text, side = key
    shown = [e for e in entries if e.side is not Side.NA] or list(entries)
    assertion = stated_assertion(shown)
    zones = {e.zone for e in shown}
    zone = zones.pop() if len(zones) == 1 else Zone.NA
    return render_finding(vocabulary, concept, assertion, side, zone, other_text)


# Process measure (decision 0010): an unsided entry written in its own sentence although
# its concept has a sided sentence. Logged like the advisory `llm_flag`, as a conflict of
# type UNSIDED_WRITTEN_SEPARATELY (one of state's ADVISORY_CONFLICT_TYPES).


def separately_written(state: State, vocabulary: Vocabulary) -> list[str]:
    """Unsided entries that get their own sentence although a sided sentence of the same
    concept exists (the fallback of the join rule). An unsided entry in the device
    sentence, which cites sided entries, is joined, not separate."""
    groups = finding_groups(state, vocabulary)
    sided_concepts = {k[:2] for k, entries in groups.items() if _sided(entries)}
    return [
        e.entry_id
        for key, entries in groups.items()
        if key[2] is Side.NA and not _sided(entries) and key[:2] in sided_concepts
        for e in entries
    ]


def log_separately_written(state: State, vocabulary: Vocabulary) -> State:
    """Record the fallback once per study (a later writer call adds nothing new)."""
    ids = separately_written(state, vocabulary)
    logged = {tuple(c.entry_ids) for c in state.conflicts if c.type == UNSIDED_WRITTEN_SEPARATELY}
    if not ids or tuple(ids) in logged:
        return state
    new = state.model_copy(deep=True)
    new.conflicts = [
        *new.conflicts,
        Conflict(entry_ids=ids, type=UNSIDED_WRITTEN_SEPARATELY, status=ConflictStatus.OPEN),
    ]
    return new


def report_region_order(vocabulary: Vocabulary) -> list[str]:
    """The fixed section order of the findings (spec v0.7.3 §2.1): the coverage list, which
    is the vocabulary's region order (DR-0012 D1). `RunManifest.for_run` records the same
    list."""
    return vocabulary.region_ids()


def plan_report(state: State, vocabulary: Vocabulary) -> list[ReportSentence]:
    """The report the evidence allows, in the fixed section order: findings by region in
    the coverage-list order, then negatives, then limitations (module docstring)."""
    order = {r: i for i, r in enumerate(report_region_order(vocabulary))}

    def section(entries: Sequence[EvidenceEntry]) -> int:
        return min(order.get(e.region, len(order)) for e in entries)

    groups = sorted(finding_groups(state, vocabulary).items(), key=lambda kv: section(kv[1]))
    sentences = [
        ReportSentence(
            text=group_sentence(vocabulary, key, entries),
            entry_ids=[e.entry_id for e in entries],
            kind=SentenceKind.FINDING,
        )
        for key, entries in groups
    ]
    sentences += [
        ReportSentence(
            text=render_negative(vocabulary, n.concept),
            entry_ids=n.entry_ids,
            kind=SentenceKind.NEGATIVE,
        )
        for n in stateable_negatives(state, vocabulary)
    ]
    sentences += [
        ReportSentence(
            text=vocabulary.limitation_sentence(r),
            kind=SentenceKind.LIMITATION,
            region=r,
        )
        for r in not_assessed(state, vocabulary)
    ]
    return sentences


def not_assessed(state: State, vocabulary: Vocabulary) -> list[str]:
    return [
        r
        for r in vocabulary.region_ids()
        if r in state.regions and state.regions[r].status is RegionStatus.NOT_ASSESSED
    ]


def with_report(
    state: State, sentences: Sequence[ReportSentence], source: ReportSource = ReportSource.WRITER
) -> State:
    """`state` with a new report version (§12.3 report versions), written by `source`."""
    new = state.model_copy(deep=True)
    report = Report(
        text=" ".join(s.text for s in sentences),
        version=len(state.report_versions) + 1,
        sentences=list(sentences),
        source=source,
    )
    new.report = report
    new.report_versions = [*new.report_versions, report]
    return new


def render_report(state: State, vocabulary: Vocabulary, source: ReportSource) -> State:
    """`state` with the rendered report as a new version, and the separately written
    unsided entries logged (decision 0010)."""
    return log_separately_written(
        with_report(state, plan_report(state, vocabulary), source), vocabulary
    )


class TemplateWriter:
    """The executor's forced template (§5.2 budget exhaustion): the same rendering as
    GENERATE_REPORT, recorded as a template report. No model call."""

    def __init__(self, vocabulary: Vocabulary) -> None:
        self.vocabulary = vocabulary

    def write(self, state: State) -> State:
        return render_report(state, self.vocabulary, ReportSource.TEMPLATE)


class ReportRunner:
    """GENERATE_REPORT: renders the report in code, without a model call (spec v0.7.3
    W-1)."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        return render_report(state, self.ctx.vocabulary, ReportSource.WRITER), Outcome.OK
