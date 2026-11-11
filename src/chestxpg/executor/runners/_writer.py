"""GENERATE_REPORT runner and the code template writer (spec §4.5 lexicon, R5; §5.1;
decisions 0005, 0010 answer 3).

`plan_report` is the report the evidence allows, rendered with the vocabulary lexicon:
- findings: present_* and indeterminate entries. A merged entry is written instead of its
  sources; entries of the same (concept, side) from several regions are written once,
  citing all of them, with the less certain assertion;
- negatives: `stateable_negatives` (the 0005 writer rule), "No {display}." once per concept;
- limitations: one fixed sentence per not_assessed region.
"No finding" is never written (R5). The writer LLM chooses only order and grouping: a
sentence is traced only if its text equals the lexicon rendering of what it cites
(checked by FINAL_CHECK).
"""

import re
from collections.abc import Sequence
from typing import Any

from pydantic import ValidationError

from chestxpg.backends.types import TextLLMRequest, TextLLMRole
from chestxpg.enums import Assertion, ConceptKind, FailureCode, Outcome, RegionStatus, Side, Zone
from chestxpg.executor.interface import NodeContext
from chestxpg.executor.runners._common import flat_schema, log_response
from chestxpg.executor.runners._config import DECODING, WRITER_TEMPLATE_ID
from chestxpg.state.models import (
    OTHER_CONCEPT_ID,
    UNSIDED_WRITTEN_SEPARATELY,
    Conflict,
    ConflictStatus,
    EvidenceEntry,
    ForcedTemplateCause,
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
# DRAFT(spec§4.5): writer output schema ID (structured sentences with entry_ids).
WRITER_SCHEMA_ID = "report_sentences_v1"


# A region belongs to a limitation sentence only (`ReportSentence`); on the other kinds the
# writer's reply may carry the region it was listed under, which is ignored.
REGION = "region"
REGIONLESS_KINDS = tuple(k.value for k in SentenceKind if k is not SentenceKind.LIMITATION)


def _writer_schema() -> dict[str, Any]:
    """The writer's reply, generated from `ReportSentence` (decision 0017 item 3 (iii)) and
    flat: a sentence is either a finding or negative without a region, or a limitation
    with its region, as the model's own rule says (amendment 2026-11-12)."""
    sentence = flat_schema(ReportSentence.model_json_schema())
    fields = {k: v for k, v in sentence["properties"].items() if k != REGION}
    region = next(t for t in sentence["properties"][REGION]["anyOf"] if t.get("type") != "null")

    def branch(kinds: list[str], with_region: bool) -> dict[str, Any]:
        properties = {**fields, "kind": {**fields["kind"], "enum": kinds}}
        required = list(sentence["required"])
        if with_region:
            properties[REGION] = region
            required.append(REGION)
        return {
            "type": "object",
            "additionalProperties": False,
            "required": required,
            "properties": properties,
        }

    items = {
        "anyOf": [
            branch(list(REGIONLESS_KINDS), with_region=False),
            branch([SentenceKind.LIMITATION.value], with_region=True),
        ]
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["sentences"],
        "properties": {"sentences": {"type": "array", "items": items}},
    }


WRITER_SCHEMA = _writer_schema()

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
        text = other_text or ""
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


def may_join(unsided: EvidenceEntry, sided: Sequence[EvidenceEntry]) -> bool:
    """An unsided entry may join a sided sentence only if it is the same or less certain
    than the assertion that sentence states (so joining never raises the certainty)."""
    return FINDING_ASSERTIONS.index(unsided.assertion) >= FINDING_ASSERTIONS.index(
        stated_assertion(sided)
    )


def finding_groups(state: State) -> dict[GroupKey, list[EvidenceEntry]]:
    """Writable findings grouped by (concept, OTHER text, side).

    The unsided-joins-sided rule (DRAFT(spec§4.5); decision 0010): an entry with side n/a
    (e.g. a full-image pleura yes/no "present") joins the sided sentence of the same
    concept and OTHER text only if
    - exactly ONE sided sentence of that concept exists (right and left, or several sides:
      no join), and
    - it is the same or less certain than that sentence's stated assertion.
    The joined sentence is rendered from its sided entries alone; the unsided entry is
    cited but never changes the text. Otherwise the unsided entry gets its own sentence
    (side n/a; with other unsided entries of the concept, the least certain is stated)."""
    sources = {i for e in state.evidence for i in e.derived_from}
    findings = [
        e for e in state.evidence if e.assertion in FINDING_ASSERTIONS and e.entry_id not in sources
    ]
    groups: dict[GroupKey, list[EvidenceEntry]] = {}
    for e in findings:
        if e.side is not Side.NA:
            groups.setdefault((e.concept, e.other_text, e.side), []).append(e)
    sided_keys = list(groups)
    for e in findings:
        if e.side is not Side.NA:
            continue
        same = [k for k in sided_keys if k[:2] == (e.concept, e.other_text)]
        if len(same) == 1 and may_join(e, groups[same[0]]):
            groups[same[0]].append(e)
        else:
            groups.setdefault((e.concept, e.other_text, Side.NA), []).append(e)
    order = {e.entry_id: i for i, e in enumerate(state.evidence)}
    return dict(sorted(groups.items(), key=lambda kv: min(order[e.entry_id] for e in kv[1])))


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


def separately_written(state: State) -> list[str]:
    """Unsided entries that get their own sentence although a sided sentence of the same
    concept exists (the fallback of the join rule)."""
    groups = finding_groups(state)
    sided_concepts = {k[:2] for k in groups if k[2] is not Side.NA}
    return [
        e.entry_id
        for key, entries in groups.items()
        if key[2] is Side.NA and key[:2] in sided_concepts
        for e in entries
    ]


def log_separately_written(state: State) -> State:
    """Record the fallback once per study (a later writer call adds nothing new)."""
    ids = separately_written(state)
    logged = {tuple(c.entry_ids) for c in state.conflicts if c.type == UNSIDED_WRITTEN_SEPARATELY}
    if not ids or tuple(ids) in logged:
        return state
    new = state.model_copy(deep=True)
    new.conflicts = [
        *new.conflicts,
        Conflict(entry_ids=ids, type=UNSIDED_WRITTEN_SEPARATELY, status=ConflictStatus.OPEN),
    ]
    return new


def plan_report(state: State, vocabulary: Vocabulary) -> list[ReportSentence]:
    """The report the evidence allows, in canonical order: findings, negatives,
    limitations."""
    sentences = [
        ReportSentence(
            text=group_sentence(vocabulary, key, entries),
            entry_ids=[e.entry_id for e in entries],
            kind=SentenceKind.FINDING,
        )
        for key, entries in finding_groups(state).items()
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


def writer_evidence(state: State, vocabulary: Vocabulary) -> list[EvidenceEntry]:
    """§5.1 "Evidence -> writer": present_* and indeterminate entries; absent entries only
    of the negatives the writer may state."""
    negatives = {i for n in stateable_negatives(state, vocabulary) for i in n.entry_ids}
    return [
        e for e in state.evidence if e.assertion in FINDING_ASSERTIONS or e.entry_id in negatives
    ]


def call_writer(ctx: NodeContext, state: State) -> list[ReportSentence] | None:
    """One writer call (TextLLM, template ID only): the planned sentences, whose order and
    grouping the writer chooses (decision 0017, T2), and the evidence they cite. None if the
    reply is unusable."""
    vocabulary = ctx.vocabulary
    call_id = ctx.new_call_id()
    request = TextLLMRequest(
        call_id=call_id,
        role=TextLLMRole.REPORT_WRITER,
        template_id=WRITER_TEMPLATE_ID,
        evidence=writer_evidence(state, vocabulary),
        not_assessed_regions=not_assessed(state, vocabulary),
        quality_flags=list(state.quality.flags),
        planned_sentences=plan_report(state, vocabulary),
        output_schema_id=WRITER_SCHEMA_ID,
        output_schema=WRITER_SCHEMA,
        decoding=DECODING,
    )
    response = ctx.backends.text_llm.generate(request)
    sentences = _sentences(response.parsed)
    log_response(
        ctx,
        request,
        call_id,
        WRITER_TEMPLATE_ID,
        response,
        Outcome.OK if sentences is not None else Outcome.PARSE_FAIL,
    )
    return sentences


def _sentences(parsed: Any) -> list[ReportSentence] | None:
    """The reply's sentences, a region on a finding or negative ignored (decision 0017
    amendment 2026-11-12); None if any sentence is invalid."""
    if not isinstance(parsed, dict) or not isinstance(parsed.get("sentences"), list):
        return None
    items = [
        {k: v for k, v in item.items() if k != REGION}
        if isinstance(item, dict) and item.get("kind") in REGIONLESS_KINDS
        else item
        for item in parsed["sentences"]
    ]
    try:
        return [ReportSentence.model_validate(item) for item in items]
    except (ValidationError, TypeError):
        return None


class TemplateWriter:
    """Code template report from the evidence (§5.2 forced template): no model call."""

    def __init__(self, vocabulary: Vocabulary) -> None:
        self.vocabulary = vocabulary

    def write(self, state: State) -> State:
        report = plan_report(state, self.vocabulary)
        return log_separately_written(with_report(state, report, ReportSource.TEMPLATE))


class WriterRunner:
    """Report writer: TextLLM constrained to the lexicon; code template if unusable."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        sentences = call_writer(self.ctx, state)
        if sentences is None:
            self.ctx.report_failure(
                FailureCode.FORCED_TEMPLATE,
                "writer reply unusable",
                cause=ForcedTemplateCause.WRITER,
            )
            return TemplateWriter(self.ctx.vocabulary).write(state), Outcome.OK
        return log_separately_written(with_report(state, sentences)), Outcome.OK
