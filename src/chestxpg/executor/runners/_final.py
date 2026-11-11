"""FINAL_CHECK runner, variants F1, F2, F4 (spec v0.7 §5.5, F3 removed by V7-5; R3;
decision 0010 answers 3, 4).

Each pass: code repairs first (add missing limitation sentences; remove unsupported
negatives, logged `unsupported_negative`), then traceability, the contradiction rules,
laterality/certainty and one LLM contradiction review. Failures trigger a regeneration
(F1 one, F4 two, F2 none); still failing a code check after the limit -> the code template
(`forced_template`). F2 therefore goes straight to the template, and no variant deletes a
finding sentence (V7-4). An LLM flag that a regeneration cannot clear (the regenerated
report is identical, or F2's limit of none) ends the loop: the report is kept and
`contradiction_unresolved` is logged.

The code template's report is checked too (CC-1): the code checks run on it and their
results are recorded as measured, with no LLM review. A template that fails a check is kept
(there is no further fallback) and `template_check_failed` names the failing checks. A
report that reaches the node already written by the template (`Report.source`, the writer's
fallback) gets the same: the code checks only, no LLM review and no regeneration.
"""

from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from chestxpg.backends.types import TextLLMRequest, TextLLMRole
from chestxpg.enums import Assertion, FailureCode, Outcome, RegionStatus, Side
from chestxpg.executor.interface import NodeContext
from chestxpg.executor.runners._common import flat_schema, log_response
from chestxpg.executor.runners._config import DECODING, FINAL_CHECK_TEMPLATE_PREFIX
from chestxpg.executor.runners._writer import (
    FINDING_ASSERTIONS,
    TemplateWriter,
    call_writer,
    group_sentence,
    may_join,
    not_assessed,
    render_negative,
    with_report,
)
from chestxpg.graph.models import FinalCheckNode
from chestxpg.state.models import (
    EvidenceEntry,
    FinalCheckResult,
    ForcedTemplateCause,
    ReportSentence,
    ReportSource,
    SentenceKind,
    State,
)
from chestxpg.state.rules import stateable_negatives
from chestxpg.vocab.vocabulary import Vocabulary

FINAL = ForcedTemplateCause.FINAL_CHECK  # cause of every forced_template here (0011)
# The checks the executor's forced template (budget exhaustion, §5.2) is checked with: all of
# them, as in F1 (CC-1).
TEMPLATE_CHECK_VARIANT = "F1"

# §5.5: regenerations per variant (F2 none: a code failure goes to the template, V7-4)
REGENERATIONS = {"F1": 1, "F2": 0, "F4": 2}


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
    """Code checks, the LLM contradiction review, regeneration per variant."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        ctx = self.ctx
        node = ctx.node
        assert isinstance(node, FinalCheckNode)
        variant = node.variant[:2] if node.variant[:2] in REGENERATIONS else "F1"
        vocab = ctx.vocabulary
        if state.report is None:
            ctx.report_failure(FailureCode.FORCED_TEMPLATE, "no report to check", cause=FINAL)
            return self._template(state, variant), Outcome.OK
        if state.report.source is ReportSource.TEMPLATE:
            # the writer's template fallback (§5.2): no LLM review, no regeneration (CC-1)
            return self._checked(state, variant), Outcome.OK

        current = state
        regenerations = 0
        unsupported = False
        while True:
            current, removed = _repair(current, vocab)
            for text in removed:
                ctx.report_failure(FailureCode.UNSUPPORTED_NEGATIVE, text)
            unsupported = unsupported or bool(removed)
            checks = _Checks(current, vocab, variant)
            flagged = self._llm_flags(current, variant)
            if not checks.failing and not flagged:
                return _finish(current, checks.result(unsupported, flagged)), Outcome.OK
            if regenerations == REGENERATIONS[variant]:
                return self._give_up(current, checks, unsupported, flagged, variant), Outcome.OK
            sentences = call_writer(ctx, current)
            regenerations += 1
            if sentences is None:
                ctx.report_failure(
                    FailureCode.FORCED_TEMPLATE, "regeneration unusable", cause=FINAL
                )
                return self._template(current, variant), Outcome.OK
            if sentences == _sentences(current) and not checks.failing:
                # answer 4: the writer is deterministic, so an LLM flag cannot be cleared
                ctx.report_failure(FailureCode.CONTRADICTION_UNRESOLVED, "identical regeneration")
                return _finish(current, checks.result(unsupported, flagged)), Outcome.OK
            current = with_report(current, sentences)

    def _give_up(
        self, current: State, checks: "_Checks", unsupported: bool, flagged: bool, variant: str
    ) -> State:
        if checks.failing:  # a code check still fails: the code template (§5.5)
            detail = (
                "still failing after regeneration"
                if REGENERATIONS[variant]
                else f"still failing ({variant}: no regeneration)"
            )
            self.ctx.report_failure(FailureCode.FORCED_TEMPLATE, detail, cause=FINAL)
            return self._template(current, variant)
        self.ctx.report_failure(FailureCode.CONTRADICTION_UNRESOLVED, "LLM flag after the limit")
        return _finish(current, checks.result(unsupported, flagged))

    def _template(self, state: State, variant: str) -> State:
        """The code template, checked with the variant's code checks (CC-1)."""
        return self._checked(TemplateWriter(self.ctx.vocabulary).write(state), variant)

    def _checked(self, state: State, variant: str) -> State:
        """A template report with its code-check results; a failing check keeps the report
        (no further fallback) and is logged."""
        checked, failing = check_template(state, self.ctx.vocabulary, variant)
        if failing:
            self.ctx.report_failure(FailureCode.TEMPLATE_CHECK_FAILED, ", ".join(failing))
        return checked

    def _llm_flags(self, state: State, variant: str) -> bool:
        """The in-pipeline LLM contradiction review (§5.5 "Rules ... + LLM")."""
        ctx = self.ctx
        call_id = ctx.new_call_id()
        template = FINAL_CHECK_TEMPLATE_PREFIX + variant
        request = TextLLMRequest(
            call_id=call_id,
            role=TextLLMRole.FINAL_CHECK,
            template_id=template,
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
        log_response(ctx, request, call_id, template, response, status)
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

    def __init__(self, state: State, vocab: Vocabulary, variant: str) -> None:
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

    @property
    def failing(self) -> set[int]:
        return self.untraced | self.contradicting | self.lateral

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
        if (
            len(keys) != 1
            or len(sides) > 1
            or any(e.assertion not in FINDING_ASSERTIONS for e in cited)
        ):
            return False
        (concept, other_text), side = next(iter(keys)), (sides.pop() if sides else Side.NA)
        unsided = [e for e in cited if e.side is Side.NA]
        if side is not Side.NA and unsided:
            # a joined sentence (decision 0010): each unsided entry is the same or less
            # certain than the sided entries' stated assertion, and no other sided sentence
            # of this concept exists in the report
            sided = [e for e in cited if e.side is not Side.NA]
            if not all(may_join(u, sided) for u in unsided):
                return False
            if self._other_sided(s, concept, other_text):
                return False
        return s.text == group_sentence(self.vocab, (concept, other_text, side), cited)

    def _other_sided(self, s: ReportSentence, concept: str, other_text: str | None) -> bool:
        """Another finding sentence of the concept with a side."""
        for t in self.sentences:
            if t is s or t.kind is not SentenceKind.FINDING:
                continue
            cited = self._cited(t) or []
            if any(
                (e.concept, e.other_text) == (concept, other_text) and e.side is not Side.NA
                for e in cited
            ):
                return True
        return False

    def _lateral(self, s: ReportSentence) -> bool:
        """Laterality/certainty: a finding's cited entries agree on side and polarity."""
        if s.kind is not SentenceKind.FINDING:
            return True
        cited = self._cited(s) or []
        sides = {e.side for e in cited if e.side is not Side.NA}
        return len(sides) <= 1 and all(e.assertion is not Assertion.ABSENT for e in cited)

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


# -- the code template's report (CC-1) ---------------------------------------------------


def check_template(state: State, vocab: Vocabulary, variant: str) -> tuple[State, list[str]]:
    """The code checks of `variant` on the template report in `state`, recorded as
    measured: no repair and no LLM review. Returns the state with the results and the names
    of the checks that fail (`FinalCheckResult` field order)."""
    checks = _Checks(state, vocab, variant)
    stateable = {n.concept: set(n.entry_ids) for n in stateable_negatives(state, vocab)}
    entries = {e.entry_id: e for e in state.evidence}
    unsupported = any(
        s.kind is SentenceKind.NEGATIVE and not _supported_negative(s, stateable, entries, vocab)
        for s in checks.sentences
    )
    result = checks.result(unsupported, flagged=False)
    return _finish(state, result), [name for name, passed in result if passed is False]


class CheckedTemplateWriter:
    """The executor's forced template (§5.2 budget exhaustion before the report): the code
    template, checked as in F1 (CC-1). The executor logs any failing check."""

    def __init__(self, vocabulary: Vocabulary) -> None:
        self.vocabulary = vocabulary

    def write(self, state: State) -> State:
        written = TemplateWriter(self.vocabulary).write(state)
        return check_template(written, self.vocabulary, TEMPLATE_CHECK_VARIANT)[0]
