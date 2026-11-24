"""Replaying a logged reply through the runners' own parsing, for run diagnostics (decision
0019; spec v0.7 §5.2, §12.3). The same code reads the reply as the runner did, so the reasons
cannot drift from what happened. Results name reasons and schema fields, never reply text.

An ASSESS_REGION call is replayed from its template ID alone: B7 makes the template name the
node's covers and crop (`assess_region:<covers joined by +>[:crop_<side>]`, plus `:strict` on
the retry), so the graph is not needed.
"""

from dataclasses import dataclass, field
from typing import Any

from chestxpg.enums import Assertion, Outcome, Side
from chestxpg.executor.runners._config import STRICT_SUFFIX
from chestxpg.executor.runners._items import IssueKind, ItemParser, ParseIssue
from chestxpg.state.rules import ParsedAnswer
from chestxpg.validation import ASSESS_TEMPLATE_PREFIX, COVERS_SEPARATOR, CROP_TEMPLATE_SUFFIX
from chestxpg.vocab.vocabulary import Vocabulary

TARGETED_FIELDS = ("assertion", "side")


@dataclass
class RegionReplay:
    """The answers the runner accepted, the issues of the items it dropped, and why the call
    itself failed (None if it did not)."""

    answers: list[ParsedAnswer] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)
    call_issue: ParseIssue | None = None
    not_seen: list[tuple[str, str]] = field(default_factory=list)  # (region, concept)


def region_template(
    vocabulary: Vocabulary, template_id: str
) -> tuple[list[str], Side | None] | None:
    """(covers, crop side) of an ASSESS_REGION template ID; None for another template, or one
    whose regions this vocabulary does not have."""
    name = template_id.removesuffix(STRICT_SUFFIX)
    if not name.startswith(ASSESS_TEMPLATE_PREFIX):
        return None
    rest = name[len(ASSESS_TEMPLATE_PREFIX) :]
    side: Side | None = None
    if CROP_TEMPLATE_SUFFIX in rest:
        rest, side_name = rest.split(CROP_TEMPLATE_SUFFIX, 1)
        if side_name not in {s.value for s in Side}:
            return None
        side = Side(side_name)
    covers = rest.split(COVERS_SEPARATOR)
    regions = set(vocabulary.region_ids())
    if not rest or any(region not in regions for region in covers):
        return None
    return covers, side


def replay_region_reply(
    vocabulary: Vocabulary,
    template_id: str,
    raw: str,
    parsed: Any,
    status: Outcome,
    *,
    other_placeholders: frozenset[str] = frozenset(),
) -> RegionReplay | None:
    """An ASSESS_REGION call's reply as the runner read it; None if `template_id` is not an
    ASSESS_REGION template of this vocabulary. `other_placeholders`: the run's OTHER
    placeholder words (its manifest's `other_placeholders`; none for earlier runs)."""
    place = region_template(vocabulary, template_id)
    if place is None:
        return None
    covers, side = place
    question_sets = [vocabulary.question_set(region) for region in covers]
    asks_yes_no = any(qs.yes_no_concepts for qs in question_sets)
    if status is not Outcome.OK:
        return RegionReplay(call_issue=_region_call_issue(raw, parsed, status, asks_yes_no))
    if not isinstance(parsed, dict):
        return RegionReplay()
    schema = vocabulary.region_output_schema(covers, crop_side=side)
    items = ItemParser(
        vocabulary,
        {qs.region: qs for qs in question_sets},
        schema,
        side,
        other_placeholders=other_placeholders,
    )
    result = items.parse(parsed)
    return RegionReplay(answers=result.answers, issues=result.issues, not_seen=result.not_seen)


def _region_call_issue(
    raw: str, parsed: Any, status: Outcome, asks_yes_no: bool
) -> ParseIssue | None:
    """Why the runner failed the whole call (its `_classify`, as reasons)."""
    common = reply_issue(raw, parsed, status)
    if common is None or common.kind is not IssueKind.OTHER_SCHEMA:
        return common
    if "findings" not in parsed:
        return ParseIssue(IssueKind.MISSING_KEY, "findings")
    if not isinstance(parsed["findings"], list):
        return ParseIssue(IssueKind.WRONG_TYPE, "findings")
    if "yes_no" not in parsed and asks_yes_no:
        return ParseIssue(IssueKind.MISSING_KEY, "yes_no")
    if "yes_no" in parsed and not isinstance(parsed["yes_no"], list):
        return ParseIssue(IssueKind.WRONG_TYPE, "yes_no")
    return common


def reply_issue(raw: str, parsed: Any, status: Outcome) -> ParseIssue | None:
    """Why any call failed as far as its reply shows: an empty reply, a refusal, no JSON
    object, or (for a parsed object) a schema problem left to the caller. None for a call
    that did not fail on its reply."""
    if status not in (Outcome.PARSE_FAIL, Outcome.REFUSED):
        return None
    if not raw.strip():
        return ParseIssue(IssueKind.EMPTY_REPLY)
    if status is Outcome.REFUSED:
        return ParseIssue(IssueKind.REFUSAL)
    if not isinstance(parsed, dict):
        return ParseIssue(IssueKind.NOT_JSON)
    return ParseIssue(IssueKind.OTHER_SCHEMA)


def replay_targeted_reply(raw: str, parsed: Any, status: Outcome) -> ParseIssue | None:
    """Why a ZOOM or PROBE reply failed (the runners' `_targeted`, as reasons)."""
    common = reply_issue(raw, parsed, status)
    if common is None or common.kind is not IssueKind.OTHER_SCHEMA:
        return common
    allowed = {"assertion": {a.value for a in Assertion}, "side": {s.value for s in Side}}
    if "assertion" not in parsed:
        return ParseIssue(IssueKind.MISSING_KEY, "assertion")
    for key in TARGETED_FIELDS:
        value = parsed.get(key)
        if key == "side" and value is None:
            continue
        if not isinstance(value, str):
            return ParseIssue(IssueKind.WRONG_TYPE, key)
        if value not in allowed[key]:
            return ParseIssue(IssueKind.INVALID_ENUM, key)
    return common
