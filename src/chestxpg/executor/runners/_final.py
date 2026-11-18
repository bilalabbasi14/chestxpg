"""FINAL_CHECK runner, the single variant F1 (spec v0.7 §5.5; v0.7.3 W-1 §2.2; R3; decision
0010).

One pass, in this order:
- code repairs: add a missing limitation sentence; remove a negative that is not a
  stateable negative (logged `unsupported_negative`, one per sentence);
- the code checks: traceability, contradiction rules (a)-(c), laterality/certainty,
  negative provenance and coverage;
- one advisory LLM contradiction review (V7-6), the node's only model call.

Nothing regenerates and nothing replaces the report: the report is rendered in code
(GENERATE_REPORT), so a regeneration would reproduce it, and F2 and F4 behaved as F1 does
(retired; I4 refuses them). The results are recorded on the report. A code check that fails
on the report as kept is logged `final_check_failed`, naming the failing checks; its expected
cause is evidence-level side inconsistency (CC-3). A repaired check does not count: the
removed negatives are logged and recorded (`negative_provenance` false). An LLM flag is
advisory: it is recorded (`contradiction` false) and logged `contradiction_unresolved`, and it
never changes the report.

The executor's forced template (§5.2 budget exhaustion) gets the same code checks, without
repairs or the review, and the same log (CC-1). FINAL_CHECK never sees it: the run stops after
it.
"""

from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from chestxpg.backends.types import TextLLMRequest, TextLLMRole
from chestxpg.enums import Assertion, FailureCode, Outcome, RegionStatus, Side
from chestxpg.executor.interface import NodeContext
from chestxpg.executor.runners._common import flat_schema, log_response
from chestxpg.executor.runners._config import DECODING, FINAL_CHECK_TEMPLATE_ID
from chestxpg.executor.runners._writer import (
    FINDING_ASSERTIONS,
    TemplateWriter,
    group_sentence,
    is_device_sentence,
    may_join,
    not_assessed,
    render_negative,
)
from chestxpg.state.models import (
    EvidenceEntry,
    FinalCheckResult,
    ReportSentence,
    SentenceKind,
    State,
)
from chestxpg.state.rules import stateable_negatives
from chestxpg.vocab.vocabulary import Vocabulary

LLM_FLAG_DETAIL = "advisory LLM flag"


# The LLM contradiction review's reply (decision 0017 item 4), whose schema is injected into
# the template. `sentence_indices` number the report's sentences from 1, as the prompt does;
# only `contradiction` decides, and a reply without a true or false there is unparsed. No
# docstring: pydantic would copy it into the schema, and so into the prompt.
class ContradictionReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contradiction: bool
    sentence_indices: list[int]
    reason: str


FINAL_CHECK_SCHEMA: dict[str, Any] = flat_schema(ContradictionReview.model_json_schema())


class FinalCheckRunner:
    """Code repairs, the code checks and the advisory LLM review, once (module docstring).
    Every FINAL_CHECK node runs F1: the variant is not read."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        ctx = self.ctx
        vocab = ctx.vocabulary
        if state.report is None:
            # I4 refuses a FINAL_CHECK before GENERATE_REPORT, which always writes a report;
            # only an unvalidated graph gets here, and there is no template fallback (spec
            # v0.7.3 §2.2), so this is an executor error
            raise RuntimeError("FINAL_CHECK reached with no report to check")
        current, removed = _repair(state, vocab)
        for text in removed:
            ctx.report_failure(FailureCode.UNSUPPORTED_NEGATIVE, text)
        flagged = self._llm_flags(current)
        checked, failing = check_report(current, vocab, unsupported=bool(removed), flagged=flagged)
        if failing:
            ctx.report_failure(FailureCode.FINAL_CHECK_FAILED, ", ".join(failing))
        if flagged:
            ctx.report_failure(FailureCode.CONTRADICTION_UNRESOLVED, LLM_FLAG_DETAIL)
        return checked, Outcome.OK

    def _llm_flags(self, state: State) -> bool:
        """The in-pipeline LLM contradiction review (§5.5 "Rules ... + LLM"), advisory."""
        ctx = self.ctx
        call_id = ctx.new_call_id()
        request = TextLLMRequest(
            call_id=call_id,
            role=TextLLMRole.FINAL_CHECK,
            template_id=FINAL_CHECK_TEMPLATE_ID,
            evidence=list(state.evidence),
            not_assessed_regions=not_assessed(state, ctx.vocabulary),
            report=state.report,
            output_schema=FINAL_CHECK_SCHEMA,
            decoding=DECODING,
        )
        response = ctx.backends.text_llm.generate(request)
        parsed = response.parsed
        found = parsed.get("contradiction") if isinstance(parsed, dict) else None
        status = Outcome.OK if isinstance(found, bool) else Outcome.PARSE_FAIL
        log_response(ctx, request, call_id, FINAL_CHECK_TEMPLATE_ID, response, status)
        return found is True


# -- code repairs ------------------------------------------------------------------------


def _sentences(state: State) -> list[ReportSentence]:
    assert state.report is not None
    return list(state.report.sentences)


def _replace_sentences(state: State, sentences: Sequence[ReportSentence]) -> State:
    """A code repair of the current version (same version number)."""
    assert state.report is not None
    new = state.model_copy(deep=True)
    assert new.report is not None
    new.report.sentences = list(sentences)
    new.report.text = " ".join(s.text for s in sentences)
    new.report_versions = [*new.report_versions[:-1], new.report]
    return new


def _repair(state: State, vocab: Vocabulary) -> tuple[State, list[str]]:
    """Coverage: add a missing limitation sentence. Negative provenance (R3): remove a
    negative that is not a stateable negative of its concept."""
    sentences = _sentences(state)
    stateable = {n.concept: set(n.entry_ids) for n in stateable_negatives(state, vocab)}
    entries = {e.entry_id: e for e in state.evidence}
    kept: list[ReportSentence] = []
    removed: list[str] = []
    for s in sentences:
        if s.kind is SentenceKind.NEGATIVE and not _supported_negative(
            s, stateable, entries, vocab
        ):
            removed.append(s.text)
            continue
        kept.append(s)
    present = {s.region for s in kept if s.kind is SentenceKind.LIMITATION}
    for region in not_assessed(state, vocab):
        if region not in present:
            kept.append(
                ReportSentence(
                    text=vocab.limitation_sentence(region),
                    kind=SentenceKind.LIMITATION,
                    region=region,
                )
            )
    if kept == sentences:
        return state, removed
    return _replace_sentences(state, kept), removed


def _supported_negative(
    s: ReportSentence,
    stateable: dict[str, set[str]],
    entries: dict[str, EvidenceEntry],
    vocab: Vocabulary,
) -> bool:
    concepts = {entries[i].concept for i in s.entry_ids if i in entries}
    if len(concepts) != 1 or not set(s.entry_ids) <= set(entries):
        return False
    (concept,) = concepts
    return (
        concept in stateable
        and set(s.entry_ids) <= stateable[concept]
        and s.text == render_negative(vocab, concept)
    )


# -- checks ------------------------------------------------------------------------------


class _Checks:
    """Traceability, contradiction rules (a)-(c) and laterality/certainty, per sentence."""

    def __init__(self, state: State, vocab: Vocabulary) -> None:
        self.sentences = _sentences(state)
        self.entries = {e.entry_id: e for e in state.evidence}
        self.state = state
        self.vocab = vocab
        self.untraced = {i for i, s in enumerate(self.sentences) if not self._traced(s)}
        self.contradicting = self._contradictions()
        self.lateral = {i for i, s in enumerate(self.sentences) if not self._lateral(s)}
        limitations = {s.region for s in self.sentences if s.kind is SentenceKind.LIMITATION}
        self.coverage = all(
            self.state.regions[r].status in (RegionStatus.ASSESSED, RegionStatus.NOT_ASSESSED)
            for r in vocab.region_ids()
            if r in self.state.regions
        ) and all(r in limitations for r in not_assessed(state, vocab))

    def result(self, unsupported: bool, flagged: bool) -> FinalCheckResult:
        return FinalCheckResult(
            coverage=self.coverage,
            traceability=not self.untraced,
            contradiction=not self.contradicting and not flagged,
            laterality=not self.lateral,
            negative_provenance=not unsupported,
        )

    def _cited(self, s: ReportSentence) -> list[EvidenceEntry] | None:
        if not s.entry_ids or not set(s.entry_ids) <= set(self.entries):
            return None
        return [self.entries[i] for i in s.entry_ids]

    def _traced(self, s: ReportSentence) -> bool:
        """Answer 3: text equals the lexicon rendering of what the sentence cites."""
        if s.kind is SentenceKind.LIMITATION:
            region = s.region or ""
            return (
                region in self.state.regions
                and self.state.regions[region].status is RegionStatus.NOT_ASSESSED
                and s.text == self.vocab.limitation_sentence(region)
            )
        cited = self._cited(s)
        if cited is None:
            return False
        if s.kind is SentenceKind.NEGATIVE:
            return True  # provenance was checked (and repaired) before
        keys = {(e.concept, e.other_text) for e in cited}
        sides = {e.side for e in cited if e.side is not Side.NA}
        if len(keys) != 1 or any(e.assertion not in FINDING_ASSERTIONS for e in cited):
            return False
        (concept, other_text) = next(iter(keys))
        unsided = [e for e in cited if e.side is Side.NA]
        sided = [e for e in cited if e.side is not Side.NA]
        if is_device_sentence(self.vocab, cited):
            # the device sentence (amendment 2026-11-19): definite devices on any sides, and
            # unsided entries the same or less certain, in one sentence without a side
            if not all(may_join(u, sided) for u in unsided):
                return False
            return s.text == group_sentence(self.vocab, (concept, other_text, Side.NA), cited)
        if len(sides) > 1:
            return False
        side = sides.pop() if sides else Side.NA
        if side is not Side.NA and unsided:
            # a joined sentence (decision 0010): each unsided entry is the same or less
            # certain than the sided entries' stated assertion, and the only other sided
            # sentence of the concept, if any, is the opposite side citing it too
            if not all(may_join(u, sided) for u in unsided):
                return False
            if not self._joins_allowed(s, side, concept, other_text, unsided):
                return False
        return s.text == group_sentence(self.vocab, (concept, other_text, side), cited)

    def _joins_allowed(
        self,
        s: ReportSentence,
        side: Side,
        concept: str,
        other_text: str | None,
        unsided: list[EvidenceEntry],
    ) -> bool:
        """A sided sentence citing unsided entries: no other sided sentence of the concept,
        or exactly one, on the opposite side of a right/left pair, that cites the same
        unsided entries (amendment 2026-11-19)."""
        others = []
        for t in self.sentences:
            if t is s or t.kind is not SentenceKind.FINDING:
                continue
            cited = self._cited(t) or []
            if any(
                (e.concept, e.other_text) == (concept, other_text) and e.side is not Side.NA
                for e in cited
            ):
                others.append(t)
        if not others:
            return True
        if len(others) != 1:
            return False
        other_cited = self._cited(others[0]) or []
        other_sides = {e.side for e in other_cited if e.side is not Side.NA}
        if {side, *other_sides} != {Side.RIGHT, Side.LEFT} or len(other_sides) != 1:
            return False
        return {u.entry_id for u in unsided} <= set(others[0].entry_ids)

    def _lateral(self, s: ReportSentence) -> bool:
        """Laterality/certainty: a finding's cited entries agree on side and polarity."""
        if s.kind is not SentenceKind.FINDING:
            return True
        cited = self._cited(s) or []
        sides = {e.side for e in cited if e.side is not Side.NA}
        one_side = len(sides) <= 1 or is_device_sentence(self.vocab, cited)  # sideless device
        return one_side and all(e.assertion is not Assertion.ABSENT for e in cited)

    # DRAFT(spec§5.5): in-pipeline contradiction rules (a)-(c) (decision 0010 answer 4).
    def _contradictions(self) -> set[int]:
        """(a) a concept stated present and absent; (b) one (concept, OTHER text) written
        both one-sided and bilateral (CC-2: the writer's grouping key, so two different
        OTHER findings never contradict); (c) a negative for a concept with a
        present_*/indeterminate entry."""
        stated: dict[tuple[str, str | None], list[tuple[int, Side]]] = {}
        negated: dict[str, list[int]] = {}
        for i, s in enumerate(self.sentences):
            cited = self._cited(s) or []
            if s.kind is SentenceKind.FINDING:
                for key in {(e.concept, e.other_text) for e in cited}:
                    sides: set[Side] = {e.side for e in cited if e.side is not Side.NA}
                    sides = sides or {Side.NA}
                    stated.setdefault(key, []).extend((i, side) for side in sides)
            elif s.kind is SentenceKind.NEGATIVE:
                for concept in {e.concept for e in cited}:
                    negated.setdefault(concept, []).append(i)
        bad: set[int] = set()
        for concept, indices in negated.items():
            same = [items for (c, _), items in stated.items() if c == concept]
            if same:  # (a)
                bad |= set(indices) | {i for items in same for i, _ in items}
            if any(
                e.concept == concept and e.assertion in FINDING_ASSERTIONS
                for e in self.entries.values()
            ):  # (c)
                bad |= set(indices)
        for items in stated.values():  # (b)
            written: set[Side] = {side for _, side in items}
            if Side.BILATERAL in written and written & {Side.RIGHT, Side.LEFT}:
                bad |= {i for i, _ in items}
        return bad


def _finish(state: State, result: FinalCheckResult) -> State:
    new = state.model_copy(deep=True)
    assert new.report is not None
    new.report.final_check = result
    new.report_versions = [*new.report_versions[:-1], new.report]
    return new


# -- the code checks of a kept report (CC-1; spec v0.7.3 §2.2) ---------------------------


def check_report(
    state: State, vocab: Vocabulary, *, unsupported: bool = False, flagged: bool = False
) -> tuple[State, list[str]]:
    """The code checks on the report in `state`, recorded on it with the review's verdict:
    no repair here. `unsupported`: a repair removed a negative; `flagged`: the LLM review
    found a contradiction. Both are recorded but neither fails a check. Returns the state with
    the results and the names of the code checks that fail on the report as it stands
    (`FinalCheckResult` field order), which `final_check_failed` logs."""
    checks = _Checks(state, vocab)
    stateable = {n.concept: set(n.entry_ids) for n in stateable_negatives(state, vocab)}
    entries = {e.entry_id: e for e in state.evidence}
    remaining = any(
        s.kind is SentenceKind.NEGATIVE and not _supported_negative(s, stateable, entries, vocab)
        for s in checks.sentences
    )
    failing = [name for name, passed in checks.result(remaining, flagged=False) if passed is False]
    return _finish(state, checks.result(unsupported or remaining, flagged)), failing


def check_template(state: State, vocab: Vocabulary) -> tuple[State, list[str]]:
    """The code checks on the forced template's report, as in F1 (CC-1)."""
    return check_report(state, vocab)


class CheckedTemplateWriter:
    """The executor's forced template (§5.2 budget exhaustion before the report): the code
    rendering, checked as in F1 (CC-1). The executor logs any failing check as
    `final_check_failed`."""

    def __init__(self, vocabulary: Vocabulary) -> None:
        self.vocabulary = vocabulary

    def write(self, state: State) -> State:
        written = TemplateWriter(self.vocabulary).write(state)
        return check_template(written, self.vocabulary)[0]
