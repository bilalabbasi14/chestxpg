"""DECIDE helpers: state summary, the suggested-action line and the advice filter
(spec §4.3, §5.1, §5.2; decision 0007)."""

import re

from chestxpg.backends.types import CallMeta, DecodingParams, EntrySummary, StateSummary
from chestxpg.state.models import ConflictStatus, State
from chestxpg.vocab.vocabulary import Vocabulary

PROCEED = "proceed"  # the DECIDE action that always exists (§4.3)

# DRAFT(spec§4.3): template IDs of the guidance (arms D/F) and controller prompts; the
# template text is written on PILOT (§3.2, §9.4).
GUIDANCE_TEMPLATE_ID = "guidance_v1"
CONTROLLER_TEMPLATE_ID = "controller_v1"

# Decoding is temperature 0 for every model except PROBE (§9.2).
DECODING = DecodingParams(temperature=0)

# Meta for a call that raised before returning: it still counts and is traced (0007).
UNAVAILABLE = "<unavailable>"
FAILED_CALL_META = CallMeta(
    model_id=UNAVAILABLE,
    model_revision=UNAVAILABLE,
    decoding=DECODING,
    tokens_in=0,
    tokens_out=0,
    latency_s=0,
)

# DRAFT(spec§4.3): assertion phrases for the advice post-check ("any active concept display
# name or synonym paired with an assertion phrase"). A sentence that contains an active
# concept term and one of these (or "no <term>") asserts a finding.
ASSERTION_PHRASES = (
    "there is", "there are", "there may be", "is present", "are present", "present",
    "absent", "no evidence of", "negative for", "positive for", "consistent with",
    "compatible with", "suggestive of", "shows", "showing", "demonstrates", "is seen",
    "are seen", "is visible", "confirmed", "likely", "probable", "possible",
    "cannot be excluded", "ruled out",
)  # fmt: skip

_SUGGESTED = re.compile(r"suggested action:\s*(\S+)\s*$", re.IGNORECASE)
_SENTENCE_SPLIT = re.compile(r"[.!?;\n]+")


def state_summary(state: State) -> StateSummary:
    """§5.1: region status, entries by concept/assertion/side, open conflicts."""
    return StateSummary(
        regions={region: rs.status for region, rs in state.regions.items()},
        entries=[
            EntrySummary(concept=e.concept, assertion=e.assertion, side=e.side)
            for e in state.evidence
        ],
        open_conflicts=sum(c.status is ConflictStatus.OPEN for c in state.conflicts),
    )


def suggested_action(advice: str) -> str | None:
    """The action named in the last "Suggested action: <id|none>" line, or None."""
    for line in reversed(advice.strip().splitlines()):
        match = _SUGGESTED.search(line.strip())
        if match:
            action = match.group(1)
            return None if action.lower() == "none" else action
        if line.strip():
            return None
    return None


def finding_terms(vocabulary: Vocabulary) -> list[str]:
    """Display names and synonyms of the active concepts, lower case."""
    terms: set[str] = set()
    for concept_id in vocabulary.active_concept_ids():
        concept = vocabulary.concept(concept_id)
        terms.update(t.lower() for t in [concept.display, *concept.synonyms] if t)
    return sorted(terms, key=len, reverse=True)


def asserts_finding(advice: str, terms: list[str]) -> bool:
    """§4.3 post-check: advice may recommend procedure only."""
    body = "\n".join(line for line in advice.splitlines() if not _SUGGESTED.search(line))
    for sentence in _SENTENCE_SPLIT.split(body.lower()):
        present = [t for t in terms if re.search(rf"\b{re.escape(t)}\b", sentence)]
        if not present:
            continue
        if any(re.search(rf"\b{re.escape(p)}\b", sentence) for p in ASSERTION_PHRASES):
            return True
        if any(re.search(rf"\bno\s+(?:\w+\s+){{0,2}}{re.escape(t)}\b", sentence) for t in present):
            return True
    return False
