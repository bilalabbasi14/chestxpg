"""VERIFY_EVIDENCE runner, variants V1-V3 (spec §5.3, §5.4; R4, R7; decision 0010 answers
2 and 5).

Entries change only through code-detected conflicts: a findings-vs-yes/no pair, an
assertion conflict between reads, a probe split, disagreeing support, a side mismatch, a
quality flag. The one LLM call is an advisory review: its flags are recorded as
`llm_flag` conflicts (a process measure) and never change an entry. In every variant the
verifier never adds entries and never creates `absent` (R4).
"""

from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict

from chestxpg.backends.types import TextLLMRequest, TextLLMRole
from chestxpg.enums import Assertion, Outcome, Side
from chestxpg.executor.interface import NodeContext
from chestxpg.executor.runners._common import flat_schema, log_response, polarity
from chestxpg.executor.runners._config import DECODING, VERIFIER_TEMPLATE_PREFIX
from chestxpg.graph.models import VerifyEvidenceNode
from chestxpg.state.models import (
    CERTAINTY_MISMATCH,
    LLM_FLAG,
    Conflict,
    ConflictStatus,
    EvidenceEntry,
    State,
    Support,
    SupportSource,
)

INDEPENDENT = (SupportSource.VLM_CROP, SupportSource.CLASSIFIER, SupportSource.PROBE)
READS = (SupportSource.VLM_CROP, SupportSource.PROBE)  # a disagreeing read makes a conflict
# conflicts between entries, resolved with each variant's group rule
GROUP_TYPES = ("finding_vs_yes_no", "assertion_conflict", CERTAINTY_MISMATCH)
# certainty order of findings, most certain first (as the writer, decision 0010)
FINDINGS = (Assertion.PRESENT_DEFINITE, Assertion.PRESENT_PROBABLE, Assertion.INDETERMINATE)
PROBE_SPLIT = "probe_split"
PRESENT = (Assertion.PRESENT_DEFINITE, Assertion.PRESENT_PROBABLE)


# The advisory review's reply, whose schema is injected into the template (decision 0017
# item 9). Parsing stays lenient: a flag naming no known entry is ignored. No docstrings
# here: pydantic would copy them into the schema, and so into the prompt.
class VerifierFlag(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_ids: list[str]
    reason: str


class VerifierReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    flags: list[VerifierFlag]


VERIFIER_SCHEMA: dict[str, Any] = flat_schema(VerifierReply.model_json_schema())


class VerifyRunner:
    """Code conflict rules per variant, then one advisory LLM review."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        node = self.ctx.node
        assert isinstance(node, VerifyEvidenceNode)
        # B1 guarantees a V1-V3 code (decision 0009); anything else is treated as V1
        variant = node.variant[:2] if node.variant[:2] in ("V1", "V2", "V3") else "V1"
        work = _Work(state, variant)
        work.quality_flags()
        work.group_conflicts()
        work.support_conflicts()
        work.side_conflicts()
        new = work.result()
        new.conflicts = [*new.conflicts, *self._llm_review(new, variant)]
        return new, Outcome.OK

    # DRAFT(spec§5.4): the verifier's one LLM call is an advisory review; its flags never
    # change an entry (decision 0010 answer 2).
    def _llm_review(self, state: State, variant: str) -> list[Conflict]:
        """Answer 2: advisory flags only, recorded as `llm_flag` conflicts."""
        ctx = self.ctx
        call_id = ctx.new_call_id()
        template = VERIFIER_TEMPLATE_PREFIX + variant
        request = TextLLMRequest(
            call_id=call_id,
            role=TextLLMRole.VERIFIER,
            template_id=template,
            evidence=list(state.evidence),
            quality_flags=list(state.quality.flags),
            output_schema=VERIFIER_SCHEMA,
            decoding=DECODING,
        )
        response = ctx.backends.text_llm.generate(request)
        flags = response.parsed.get("flags") if isinstance(response.parsed, dict) else None
        if not isinstance(flags, list):
            log_response(ctx, request, call_id, template, response, Outcome.PARSE_FAIL)
            return []
        log_response(ctx, request, call_id, template, response)
        known = {e.entry_id for e in state.evidence}
        out: list[Conflict] = []
        for flag in flags:
            ids = (
                [i for i in flag.get("entry_ids", []) if i in known]
                if isinstance(flag, dict)
                else []
            )
            if ids:
                out.append(Conflict(entry_ids=ids, type=LLM_FLAG, status=ConflictStatus.OPEN))
        return out


class _Work:
    """The verifier's working copy: entries by ID (file order) and conflicts."""

    def __init__(self, state: State, variant: str) -> None:
        self.state = state
        self.variant = variant
        self.entries: dict[str, EvidenceEntry] = {e.entry_id: e for e in state.evidence}
        self.conflicts: list[Conflict] = [c.model_copy() for c in state.conflicts]
        self.settled: set[str] = set()  # entries a group conflict decided this visit

    def result(self) -> State:
        new = self.state.model_copy(deep=True)
        new.evidence = list(self.entries.values())
        new.conflicts = self.conflicts
        return new

    def _set(self, entry_id: str, assertion: Assertion) -> None:
        entry = self.entries[entry_id]
        if assertion is Assertion.ABSENT and entry.assertion is not Assertion.ABSENT:
            assertion = Assertion.INDETERMINATE  # R4: never create absent
        if entry.assertion is not assertion:
            self.entries[entry_id] = entry.replace(assertion=assertion)

    # -- quality flags (§5.3; answer 5) --------------------------------------------------

    # DRAFT(spec§5.3): quality flags name affected coverage regions; present_* there ->
    # indeterminate, absent stays absent but is not writable (decision 0010 answer 5).
    def quality_flags(self) -> None:
        flagged = set(self.state.quality.flags)
        for entry_id, entry in list(self.entries.items()):
            if entry.region in flagged and entry.assertion in PRESENT:
                self._set(entry_id, Assertion.INDETERMINATE)  # absent stays (not writable)

    # -- conflicts between entries -------------------------------------------------------

    def group_conflicts(self) -> None:
        self._detect_assertion_conflicts()
        self._detect_certainty_mismatches()
        for conflict in self.conflicts:
            if conflict.status is not ConflictStatus.OPEN:
                continue
            ids = [i for i in conflict.entry_ids if i in self.entries]
            if conflict.type == PROBE_SPLIT:  # split probe answers -> indeterminate (§5.3)
                for i in ids:
                    self._set(i, Assertion.INDETERMINATE)
                conflict.status = ConflictStatus.DOWNGRADED
            elif conflict.type in GROUP_TYPES:
                conflict.status = self._resolve_group(ids)
            else:
                continue
            self.settled.update(ids)

    def _detect_assertion_conflicts(self) -> None:
        """Present vs absent reads of one concept in one region not yet linked."""
        linked = {i for c in self.conflicts for i in c.entry_ids}
        keys = dict.fromkeys((e.region, e.concept) for e in self.entries.values())
        for region, concept in keys:
            same = [e for e in self.entries.values() if (e.region, e.concept) == (region, concept)]
            present = [e.entry_id for e in same if e.assertion in PRESENT]
            absent = [e.entry_id for e in same if e.assertion is Assertion.ABSENT]
            ids = [*present, *absent]
            if present and absent and not set(ids) & linked:
                self.conflicts.append(
                    Conflict(entry_ids=ids, type="assertion_conflict", status=ConflictStatus.OPEN)
                )

    def _detect_certainty_mismatches(self) -> None:
        """An unsided entry MORE certain than the sided entries of its concept (decision
        0010). Only where exactly one side is recorded: that is where the writer would
        join them, so a disagreement must be settled here, by the variant, rather than by
        the writer writing two sentences that say different things."""
        sources = {i for e in self.entries.values() for i in e.derived_from}
        findings = [
            e
            for e in self.entries.values()
            if e.assertion in FINDINGS and e.entry_id not in sources
        ]
        linked = {i for c in self.conflicts for i in c.entry_ids}
        for concept, other_text in dict.fromkeys((e.concept, e.other_text) for e in findings):
            same = [e for e in findings if (e.concept, e.other_text) == (concept, other_text)]
            sided = [e for e in same if e.side is not Side.NA]
            if len({e.side for e in sided}) != 1:
                continue
            stated = max(FINDINGS.index(e.assertion) for e in sided)  # the writer's assertion
            surer = [e for e in same if e.side is Side.NA and FINDINGS.index(e.assertion) < stated]
            ids = [e.entry_id for e in sided] + [e.entry_id for e in surer]
            if surer and not set(ids) & linked:
                self.conflicts.append(
                    Conflict(entry_ids=ids, type=CERTAINTY_MISMATCH, status=ConflictStatus.OPEN)
                )

    def _resolve_group(self, ids: list[str]) -> ConflictStatus:
        """An assertion conflict between entries (§5.4 rule 1, per variant)."""
        entries = [self.entries[i] for i in ids]
        supports = [s for e in entries for s in e.support if s.source in INDEPENDENT]
        if self.variant == "V2" and sum(s.agrees is False for s in supports) < 2:
            return ConflictStatus.RESOLVED  # keep the full-image reads
        last_crop = _last_crop(supports)
        if self.variant == "V3" and last_crop is not None:
            return self._toward(ids, last_crop)
        backed = {
            polarity(e.assertion): e.assertion
            for e in entries
            for s in e.support
            if s.source in INDEPENDENT and s.agrees
        }
        if len(backed) == 1:  # independent agreement with exactly one side
            return self._toward(ids, next(iter(backed.values())))
        for i in ids:
            self._set(i, Assertion.INDETERMINATE)
        return ConflictStatus.DOWNGRADED

    def _toward(self, ids: Iterable[str], assertion: Assertion) -> ConflictStatus:
        for i in ids:
            self._set(i, assertion)
        return (
            ConflictStatus.RESOLVED
            if assertion is not Assertion.ABSENT
            else ConflictStatus.DOWNGRADED
        )

    # -- disagreeing support on one entry ------------------------------------------------

    def support_conflicts(self) -> None:
        for entry_id, entry in list(self.entries.items()):
            if entry_id in self.settled:
                continue
            # neutral support (agrees None, V7-12) is neither for nor against the entry
            against = [s for s in entry.support if s.source in INDEPENDENT and s.agrees is False]
            if not against:
                continue
            reads = [s for s in against if s.source in READS]
            if not reads:  # V1 rule 3: classifier disagreement without conflict -> flag only
                self.conflicts.append(
                    Conflict(
                        entry_ids=[entry_id],
                        type="classifier_disagreement",
                        status=ConflictStatus.OPEN,
                    )
                )
                continue
            self.conflicts.append(
                Conflict(
                    entry_ids=[entry_id],
                    type="support_disagreement",
                    status=self._resolve_single(entry_id, against),
                )
            )

    def _resolve_single(self, entry_id: str, against: list[Support]) -> ConflictStatus:
        entry = self.entries[entry_id]
        last_crop = _last_crop(against)
        if self.variant == "V3" and last_crop is not None:
            return self._toward([entry_id], last_crop)
        if self.variant == "V2" and len(against) < 2:
            return ConflictStatus.RESOLVED  # keep the full-image read
        shared = _shared_polarity(against)
        if len(against) >= 2 and last_crop is not None and polarity(last_crop) == shared:
            # V1 rule 3 / V2: independent sources agree with each other against the read
            return self._toward([entry_id], last_crop)
        if any(s.source in INDEPENDENT and s.agrees for s in entry.support):
            return ConflictStatus.RESOLVED  # another independent source backs the read
        self._set(entry_id, Assertion.INDETERMINATE)  # unresolved disagreement (§5.3)
        return ConflictStatus.DOWNGRADED

    # -- side conflicts (R7) -------------------------------------------------------------

    def side_conflicts(self) -> None:
        for entry_id, entry in list(self.entries.items()):
            if entry.side is Side.NA:
                continue
            other_sides = [
                s
                for s in entry.support
                if s.source in INDEPENDENT and s.side not in (None, Side.NA, entry.side)
            ]
            if not other_sides:
                continue
            backed = any(
                s.source in INDEPENDENT and s.side == entry.side and s.agrees for s in entry.support
            )
            if backed:
                continue
            self.entries[entry_id] = entry.replace(side=Side.NA)  # R7: side never guessed
            self.conflicts.append(
                Conflict(
                    entry_ids=[entry_id], type="side_conflict", status=ConflictStatus.DOWNGRADED
                )
            )


def _last_crop(supports: list[Support]) -> Assertion | None:
    """What the latest crop read said, if any."""
    said = [s.assertion for s in supports if s.source is SupportSource.VLM_CROP and s.assertion]
    return said[-1] if said else None


def _shared_polarity(supports: list[Support]) -> str | None:
    found = {polarity(s.assertion) for s in supports if s.assertion is not None}
    return found.pop() if len(found) == 1 else None
