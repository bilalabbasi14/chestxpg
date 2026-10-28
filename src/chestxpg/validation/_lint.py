"""B8: draft content linter for edge text (spec §7.4; decision 0009). The full linter is M7.

Blocked in `guidance` and `pitfalls`: numeric priors, study-ID patterns, presence or
prevalence wording, co-occurrence rules between findings, finding terms of concepts that
are not active, blockable terms of excluded and derived concepts (V7-9), and (when DEV texts
are given) an 8-token overlap with DEV reports. The §7.4 allowed-template whitelist is
dropped (v0.7.2 V72-3) and is not enforced here.
"""

import re
from collections.abc import Iterable, Mapping, Sequence

from chestxpg.enums import ConceptStatus
from chestxpg.graph.models import Graph
from chestxpg.validation import _rules as r
from chestxpg.validation.result import CheckFailure, CheckId, edge_location
from chestxpg.vocab.vocabulary import Vocabulary

# Identifier tokens removed before matching: all caps (ZOOM, V1, OTHER) or containing "_"
# (OLD_SCAR, assess_heart); B9 reads these as IDs.
_IDENTIFIER = re.compile(
    r"(?<![A-Za-z0-9_])(?:[A-Z][A-Z0-9]+|[A-Za-z0-9]*_[A-Za-z0-9_]*)(?![A-Za-z0-9_])"
)
_SENTENCE_END = re.compile(r"[.;!?]+")
_TOKEN = re.compile(r"[a-z0-9]+")


def check_b8(
    graph: Graph, vocabulary: Vocabulary, dev_texts: Sequence[str] | None
) -> list[CheckFailure]:
    active_terms, blocked_terms = _terms(vocabulary)
    blockable = _blockable(vocabulary)
    dev_grams = _ngrams_of(dev_texts or [])
    out: list[CheckFailure] = []
    for edge in graph.edges:
        for field, text in (("guidance", edge.guidance), ("pitfalls", edge.pitfalls)):
            if not text:
                continue
            for problem in lint_text(text, active_terms, blocked_terms, dev_grams, blockable):
                out.append(
                    CheckFailure(
                        check=CheckId.B8,
                        message=f"{field}: {problem}",
                        location=edge_location(edge.source, edge.target),
                    )
                )
    return out


def lint_text(
    text: str,
    active_terms: dict[str, str],
    blocked_terms: set[str],
    dev_grams: set[tuple[str, ...]],
    blockable: Mapping[str, str] | None = None,
) -> Iterable[str]:
    """Problems found in one edge text, one message per rule. `blockable`: term -> concept
    ID of the blockable terms to block (`_blockable`), the longest matching term named."""
    plain = _IDENTIFIER.sub(" ", text).lower()

    for pattern in r.NUMERIC_PRIOR_PATTERNS:
        if found := pattern.search(plain):
            yield f"numeric prior {found.group().strip()!r}"
            break
    for pattern in r.STUDY_ID_PATTERNS:
        if found := pattern.search(plain):
            yield f"study-ID pattern {found.group().strip()!r}"
            break
    if phrase := _first_phrase(plain, r.PREVALENCE_PHRASES):
        yield f"presence/prevalence wording {phrase!r}"
    for sentence in _SENTENCE_END.split(plain):
        concepts = {concept for term, concept in active_terms.items() if _has(sentence, term)}
        connector = _first_phrase(sentence, r.COOCCURRENCE_CONNECTORS)
        if len(concepts) >= 2 and connector:
            yield f"co-occurrence rule between {sorted(concepts)} ({connector!r})"
            break
    if term := next((t for t in sorted(blocked_terms) if _has(plain, t)), None):
        yield f"finding term {term!r} is not an active concept display name or synonym"
    longest_first = sorted((blockable or {}).items(), key=lambda item: (-len(item[0]), item[0]))
    if hit := next(((t, c) for t, c in longest_first if _has(plain, t)), None):
        yield f"term {hit[0]!r} of excluded or derived concept {hit[1]}"
    if dev_grams and _ngrams(_TOKEN.findall(text.lower())) & dev_grams:
        yield f"{r.DEV_OVERLAP_TOKENS}-token overlap with a DEV report"


def _terms(vocabulary: Vocabulary) -> tuple[dict[str, str], set[str]]:
    """Active concept terms (term -> concept ID) and blocked terms: display names and
    synonyms of concepts that are neither active nor OTHER, unless also an active term."""
    active: dict[str, str] = {}
    other_terms: set[str] = set()
    for concept_id in vocabulary.concept_ids():
        concept = vocabulary.concept(concept_id)
        terms = {t.lower() for t in [concept.display, *concept.synonyms] if t}
        if concept.status is ConceptStatus.ACTIVE:
            active.update({term: concept_id for term in terms})
        elif concept.status is not ConceptStatus.OTHER:
            other_terms |= terms
    return active, other_terms - set(active)


def _blockable(vocabulary: Vocabulary) -> dict[str, str]:
    """Blockable terms (lower case) -> concept ID, for excluded and derived concepts (V7-9).
    Empty with vocabulary v0.1, which lists none."""
    return {
        term.lower(): concept_id
        for concept_id in vocabulary.concept_ids()
        if vocabulary.concept(concept_id).status in r.BLOCKABLE_STATUSES
        for term in vocabulary.concept(concept_id).blockable_terms
    }


def _first_phrase(text: str, phrases: Iterable[str]) -> str | None:
    return next((p for p in phrases if _has(text, p)), None)


def _has(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


def _ngrams(tokens: list[str]) -> set[tuple[str, ...]]:
    n = r.DEV_OVERLAP_TOKENS
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def _ngrams_of(texts: Iterable[str]) -> set[tuple[str, ...]]:
    grams: set[tuple[str, ...]] = set()
    for text in texts:
        grams |= _ngrams(_TOKEN.findall(text.lower()))
    return grams
