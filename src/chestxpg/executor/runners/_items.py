"""Item-by-item parsing of a `region_findings_v2` reply (spec §5.2; decisions 0004 note,
0010). A reply is never validated whole against the strict schema: each item is checked
against its own (region, concept) branch, so one bad item cannot fail the region.

Per findings item (§5.2 "Concept outside the region's schema"):
1. the concept is the region's (by ID, display name or synonym) -> check the item;
2. otherwise OTHER, if the text passes the runtime OTHER checks (token limit, B8 linter, no
   leading negation cue, no blockable term of an excluded or derived concept; V7-9);
3. otherwise dropped, logged `concept_unmapped`.
Both routes to OTHER (concept OTHER with `other_text`, or the text given as the concept
name) pass the same checks.
An item whose attributes fall outside its branch is dropped, logged `parse_fail` with
detail "item: ..." (never `mark_not_assessed`). Two exceptions keep an otherwise valid finding
(decision 0010 amendment 2026-11-20), logged `attribute_coerced` once per finding:
- severity is not asked (D13): code sets `n/a`, and a severity the model gives anyway is
  ignored, logged only if it is not `n/a`;
- an invalid or missing side or zone becomes `n/a`, where the branch lists `n/a`. Where the
  region or crop fixes the side (no `n/a`, vocabulary v0.2 C1), a wrong side still drops the
  finding. OTHER, whose side is optional, loses an invalid side.

A findings item answered `not_seen` (the checklist reply value of a template set with
`region_findings_checklist`; researcher decision 2026-11-23) means "not seen in this region":
it creates no entry, never `absent` (R1: absent comes only from yes/no answers), and no
failure. Its (region, concept) is listed in `ItemResult.not_seen` when the concept is the
region's own; one of an unknown concept is ignored. A yes/no answer has no such value.

A findings item answered `absent` for a concept the region asks as a yes/no question (task 3d
round 2: the model put Part 2's answer in the findings list) becomes that question's answer
when the reply's yes/no list does not answer it, logged `attribute_coerced`. The question was
asked in the same prompt, so the entry is still an explicit answer (R1). Where the yes/no
list answers it, the item is dropped as before; `absent` for any other concept is dropped.

A read keeps at most one OTHER item per region (task 3d round 2; the prompt and schema already
ask for at most one): the first that passes its checks. A later one is dropped, logged
`parse_fail` ("a second OTHER item"), with the issue `other_limit`.

An OTHER item that names no finding is dropped before that limit is applied, logged
`parse_fail` ("names no finding"), with the issue `other_not_finding` (task 3d round 2;
researcher approval 2026-11-24): its whole text is one of the run's placeholder words
(`RunnerConfig.other_placeholders`, from config), or every word of at least four letters in it
is a word of its region's scope or display name in the vocabulary (the model naming the
region's structure). Two words match if one starts with the other, or both start with the same
`STEM` letters: "lungs" matches "lung", "mediastinum" matches "mediastinal".

Each drop also gives `ParseIssue`s: a reason from a closed set and the schema field it concerns
(decision 0019), for run diagnostics. Neither ever holds a value from the reply.
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as SchemaError

from chestxpg.enums import Assertion, ConceptStatus, FailureCode, Side, Zone
from chestxpg.state.rules import ParsedAnswer, yes_no_side
from chestxpg.validation import lint_blockable_terms, lint_terms, lint_text
from chestxpg.vocab.vocabulary import QuestionSet, Vocabulary

SEVERITY_NA = "n/a"
NA = "n/a"  # Side.NA and Zone.NA
SEVERITY = "severity"
COERCIBLE = ("side", "zone")  # in the order they are logged, then severity
NOT_SEEN = "not_seen"  # a findings reply value only, never an assertion
# an OTHER text names no finding if its words of at least WORD_MIN letters all match words of the
# region's scope and display name (one starts with the other, or both share their first STEM
# letters). DRAFT(task 3d round 2): set on PILOT counts; the shortest scope words in vocabulary
# v0.3 have four letters ("hila", "ribs"); STEM 5 would make "cardiomegaly" match "cardiac".
WORD_MIN = 4
STEM = 7
_WORD = re.compile(r"[a-z]+")


class IssueKind(StrEnum):
    """Why a reply or one of its items failed (decision 0019)."""

    EMPTY_REPLY = "empty_reply"
    REFUSAL = "refusal"
    NOT_JSON = "not_json"
    MISSING_KEY = "missing_key"
    INVALID_ENUM = "invalid_enum"
    WRONG_TYPE = "wrong_type"
    UNEXPECTED_KEY = "unexpected_key"
    CONCEPT_UNMAPPED = "concept_unmapped"
    CONCEPT_NOT_ASKED = "concept_not_asked"
    OTHER_SCHEMA = "other_schema"
    OTHER_LIMIT = "other_limit"
    OTHER_NOT_FINDING = "other_not_finding"


@dataclass(frozen=True)
class ParseIssue:
    """A reason, and the schema field it concerns: a property name of the schema, never a
    key or value taken from the reply. None when there is no such field."""

    kind: IssueKind
    field: str | None = None


@dataclass
class ItemResult:
    answers: list[ParsedAnswer] = field(default_factory=list)
    drops: list[tuple[FailureCode, str]] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)
    coerced: list[str] = field(default_factory=list)  # one detail per kept, coerced finding
    not_seen: list[tuple[str, str]] = field(default_factory=list)  # (region, concept)


class ItemParser:
    def __init__(
        self,
        vocabulary: Vocabulary,
        question_sets: dict[str, QuestionSet],
        schema: dict[str, Any],
        crop_side: Side | None,
        *,
        other_placeholders: frozenset[str] = frozenset(),
    ) -> None:
        self.vocabulary = vocabulary
        self.other_placeholders = other_placeholders
        self.sets = question_sets
        self.crop_side = crop_side
        self.other_id = next(
            c
            for c in vocabulary.concept_ids()
            if vocabulary.concept(c).status is ConceptStatus.OTHER
        )
        self.findings = _branches(schema, "findings")
        self.yes_no = _branches(schema, "yes_no")
        self.terms = _concept_terms(vocabulary)
        self.lint_active, self.lint_blocked = lint_terms(vocabulary)
        self.negation_cues = [c.lower() for c in vocabulary.negation_cues()]
        # V7-9: blockable terms of excluded and derived concepts (§4.5 R5 and the excluded
        # status: "never written, including as OTHER text"), as the B8 linter blocks them
        self.blockable = lint_blockable_terms(vocabulary)

    def parse(self, parsed: dict[str, Any]) -> ItemResult:
        result = ItemResult()
        self.answered = self._answered(parsed.get("yes_no", []))
        self.other_kept: set[str] = set()
        for item in parsed.get("findings", []):
            self._finding(item, result)
        for item in parsed.get("yes_no", []):
            self._answer(item, result)
        return result

    # -- findings ------------------------------------------------------------------------

    def _finding(self, item: Any, result: ItemResult) -> None:
        region = self._region(item, result, "findings")
        if region is None:
            return
        text = str(item.get("concept", ""))
        concept = self._lookup(text, self.sets[region].finding_concepts)
        if item.get("assertion") == NOT_SEEN:
            if concept is not None and concept != self.other_id:
                result.not_seen.append((region, concept))
            return
        if self._moved_to_yes_no(item, region, text, result):
            return
        if concept is None or concept == self.other_id:
            self._other(item, region, text, result)
            return
        candidate = {**item, "concept": concept}
        severity = candidate.pop(SEVERITY, SEVERITY_NA)  # not asked (D13)
        changed = [] if severity == SEVERITY_NA else [SEVERITY]
        candidate, coerced = _coerced(self.findings.get((region, concept)), candidate)
        if self._valid(self.findings, region, concept, candidate, result):
            self._log_coerced(result, concept, region, coerced + changed)
            result.answers.append(
                ParsedAnswer(
                    region=region,
                    concept=concept,
                    assertion=Assertion(candidate["assertion"]),
                    side=Side(candidate["side"]),
                    zone=Zone(candidate["zone"]),
                    severity=SEVERITY_NA,
                )
            )

    def _answered(self, items: Any) -> set[tuple[str, str]]:
        """The (region, concept) pairs the reply's yes/no list answers."""
        answered = set()
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict) or item.get("region") not in self.sets:
                continue
            region = str(item["region"])
            text = str(item.get("concept", ""))
            concept = self._lookup(text, self.sets[region].yes_no_concepts)
            if concept is not None:
                answered.add((region, concept))
        return answered

    def _moved_to_yes_no(
        self, item: dict[str, Any], region: str, text: str, result: ItemResult
    ) -> bool:
        """A findings item answering a yes/no question of the region `absent`, which the
        yes/no list leaves unanswered: recorded as that question's answer."""
        if item.get("assertion") != Assertion.ABSENT.value:
            return False
        concept = self._lookup(text, self.sets[region].yes_no_concepts)
        if concept is None or (region, concept) in self.answered:
            return False
        self.answered.add((region, concept))
        before = len(result.answers)
        self._answer({"region": region, "concept": concept, "answer": item["assertion"]}, result)
        if len(result.answers) > before:
            result.coerced.append(
                f"item: {concept} in {region}: findings answer absent -> yes/no answer"
            )
        return True

    def _other(self, item: dict[str, Any], region: str, text: str, result: ItemResult) -> None:
        other_text = str(item.get("other_text") or text).strip()
        problems = list(lint_text(other_text, self.lint_active, self.lint_blocked, set()))
        if len(other_text.split()) > self.vocabulary.other_max_tokens():
            problems.append(f"more than {self.vocabulary.other_max_tokens()} tokens")
        problems += self._disguised(other_text)
        if not other_text or problems:
            result.drops.append(
                (FailureCode.CONCEPT_UNMAPPED, f"{text!r} in {region}: not OTHER ({problems})")
            )
            result.issues.append(ParseIssue(IssueKind.CONCEPT_UNMAPPED, "concept"))
            return
        side = item.get("side")
        candidate: dict[str, Any] = {
            "region": region,
            "concept": self.other_id,
            "other_text": other_text,
            "assertion": item.get("assertion"),
        }
        if side not in (None, Side.NA.value):
            candidate["side"] = side
        candidate, coerced = _coerced(self.findings.get((region, self.other_id)), candidate)
        if self._valid(self.findings, region, self.other_id, candidate, result):
            if self._names_no_finding(region, other_text):
                detail = f"item: {self.other_id} in {region}: names no finding"
                result.drops.append((FailureCode.PARSE_FAIL, detail))
                result.issues.append(ParseIssue(IssueKind.OTHER_NOT_FINDING, "other_text"))
                return
            if region in self.other_kept:
                detail = f"item: {self.other_id} in {region}: a second OTHER item"
                result.drops.append((FailureCode.PARSE_FAIL, detail))
                result.issues.append(ParseIssue(IssueKind.OTHER_LIMIT, "concept"))
                return
            self.other_kept.add(region)
            self._log_coerced(result, self.other_id, region, coerced)
            result.answers.append(
                ParsedAnswer(
                    region=region,
                    concept=self.other_id,
                    assertion=Assertion(candidate["assertion"]),
                    side=Side(candidate.get("side", Side.NA.value)),
                    zone=Zone.NA,
                    severity=SEVERITY_NA,
                    other_text=other_text,
                )
            )

    def _names_no_finding(self, region: str, text: str) -> bool:
        """A placeholder word of the run, or only words of the region's own scope."""
        if text.strip().strip(".").strip().lower() in self.other_placeholders:
            return True
        words = [w for w in _WORD.findall(text.lower()) if len(w) >= WORD_MIN]
        if not words:
            return False
        own = " ".join(
            [*self.vocabulary.region_scope(region), self.vocabulary.region_display(region)]
        )
        scope = {w for w in _WORD.findall(own.lower()) if len(w) >= WORD_MIN}
        return all(any(_same_word(w, s) for s in scope) for w in words)

    def _disguised(self, text: str) -> list[str]:
        """V7-9: text that starts with a negation cue (a disguised negative, R2/R5) or holds
        a blockable term of an excluded or derived concept."""
        plain = text.lower()
        problems = [
            f"starts with the negation cue {cue!r}"
            for cue in self.negation_cues
            if re.match(rf"{re.escape(cue)}(?![a-z0-9])", plain)
        ]
        problems += [
            f"term {term!r} of {status_of} concept {concept}"
            for term, concept in self.blockable.items()
            if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", plain)
            for status_of in [self.vocabulary.concept(concept).status.value]
        ]
        return problems

    # -- yes/no answers ------------------------------------------------------------------

    def _answer(self, item: Any, result: ItemResult) -> None:
        region = self._region(item, result, "yes_no")
        if region is None:
            return
        text = str(item.get("concept", ""))
        concept = self._lookup(text, self.sets[region].yes_no_concepts)
        if concept is None:
            result.drops.append(
                (FailureCode.CONCEPT_UNMAPPED, f"yes/no {text!r} in {region}: not asked")
            )
            result.issues.append(ParseIssue(IssueKind.CONCEPT_UNMAPPED, "concept"))
            return
        if self._valid(self.yes_no, region, concept, {**item, "concept": concept}, result):
            result.answers.append(
                ParsedAnswer(
                    region=region,
                    concept=concept,
                    assertion=Assertion(item["answer"]),
                    side=yes_no_side(self.vocabulary, region, concept, crop_side=self.crop_side),
                    zone=Zone.NA,
                    severity=SEVERITY_NA,
                    from_yes_no=True,
                )
            )

    # -- shared --------------------------------------------------------------------------

    @staticmethod
    def _log_coerced(result: ItemResult, concept: str, region: str, names: list[str]) -> None:
        if names:
            result.coerced.append(f"item: {concept} in {region}: {', '.join(names)} -> {NA}")

    def _region(self, item: Any, result: ItemResult, key: str) -> str | None:
        if not isinstance(item, dict):
            result.drops.append((FailureCode.PARSE_FAIL, f"item: not an object: {item!r}"))
            result.issues.append(ParseIssue(IssueKind.WRONG_TYPE, key))
            return None
        region = item.get("region")
        if region not in self.sets:
            result.drops.append((FailureCode.PARSE_FAIL, f"item: region {region!r} not covered"))
            result.issues.append(ParseIssue(IssueKind.INVALID_ENUM, "region"))
            return None
        return str(region)

    def _lookup(self, text: str, allowed: list[str]) -> str | None:
        """The allowed concept named by `text`: its ID, display name or a synonym."""
        key = text.strip().lower()
        for concept in allowed:
            if key == concept.lower() or key in self.terms.get(concept, set()):
                return concept
        return None

    def _valid(
        self,
        branches: dict[tuple[str, str], dict[str, Any]],
        region: str,
        concept: str,
        candidate: dict[str, Any],
        result: ItemResult,
    ) -> bool:
        branch = branches.get((region, concept))
        if branch is None:
            result.drops.append((FailureCode.PARSE_FAIL, f"item: {concept} not asked in {region}"))
            result.issues.append(ParseIssue(IssueKind.CONCEPT_NOT_ASKED, "concept"))
            return False
        found = list(Draft202012Validator(branch).iter_errors(candidate))
        if found:
            errors = sorted(e.message for e in found)
            result.drops.append((FailureCode.PARSE_FAIL, f"item: {concept} in {region}: {errors}"))
            issues = [i for e in found for i in schema_issues(e, branch)]
            result.issues += list(dict.fromkeys(issues))
            return False
        return True


def schema_issues(error: SchemaError, schema: dict[str, Any]) -> list[ParseIssue]:
    """The issues one schema error stands for. A field is named only if it is a property of
    `schema`; a value in an enum field that is not a string is the wrong type."""
    properties = set(schema.get("properties", {}))
    if error.validator == "required":
        given = error.instance if isinstance(error.instance, dict) else {}
        required = error.validator_value if isinstance(error.validator_value, list) else []
        return [
            ParseIssue(IssueKind.MISSING_KEY, key)
            for key in required
            if key not in given and key in properties
        ] or [ParseIssue(IssueKind.MISSING_KEY)]
    if error.validator == "additionalProperties":
        return [ParseIssue(IssueKind.UNEXPECTED_KEY)]
    last = error.path[-1] if error.path else None
    name = last if isinstance(last, str) and last in properties else None
    if error.validator in ("enum", "const"):
        kind = IssueKind.INVALID_ENUM if isinstance(error.instance, str) else IssueKind.WRONG_TYPE
        return [ParseIssue(kind, name)]
    if error.validator == "type":
        return [ParseIssue(IssueKind.WRONG_TYPE, name)]
    return [ParseIssue(IssueKind.OTHER_SCHEMA, name)]


def _coerced(
    branch: dict[str, Any] | None, candidate: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """The candidate with each invalid or missing side or zone set to n/a, where the branch
    lists n/a (an optional side is left out instead), and the attributes changed; or the
    candidate unchanged, if that does not make it valid. Nothing changes without a branch."""
    if branch is None or Draft202012Validator(branch).is_valid(candidate):
        return candidate, []
    fixed, changed = dict(candidate), []
    properties, required = branch.get("properties", {}), branch.get("required", [])
    for name in COERCIBLE:
        allowed = properties.get(name, {}).get("enum")
        if allowed is None or (name not in candidate and name not in required):
            continue
        if not any(candidate.get(name) == value for value in allowed):
            if name not in required:
                del fixed[name]
            elif NA in allowed:
                fixed[name] = NA
            else:
                continue
            changed.append(name)
    if changed and Draft202012Validator(branch).is_valid(fixed):
        return fixed, changed
    return candidate, []


def _branches(schema: dict[str, Any], key: str) -> dict[tuple[str, str], dict[str, Any]]:
    items = schema["properties"][key].get("items", {})
    return {
        (b["properties"]["region"]["const"], b["properties"]["concept"]["const"]): b
        for b in items.get("anyOf", [])
    }


def _concept_terms(vocabulary: Vocabulary) -> dict[str, set[str]]:
    terms: dict[str, set[str]] = {}
    for concept_id in vocabulary.active_concept_ids():
        concept = vocabulary.concept(concept_id)
        terms[concept_id] = {t.lower() for t in [concept.display, *concept.synonyms] if t}
    return terms


def _same_word(a: str, b: str) -> bool:
    """One word starts with the other, or both start with the same STEM letters."""
    return a.startswith(b) or b.startswith(a) or (len(a) >= STEM and a[:STEM] == b[:STEM])
