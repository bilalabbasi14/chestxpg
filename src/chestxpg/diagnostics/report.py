"""Run diagnostics from a run's logs (decision 0019; spec v0.7 §5.2, §10.2, §12.3).

The report holds counts and timings only. Every string in it comes from a closed set: the
run's node IDs (its manifest), listed template IDs (the template manifests), vocabulary
concepts, enum values, final-check names, reason kinds and schema field names. A logged value
outside its set is replaced by a fixed placeholder, so no reply text, advice, reason, report
text, ID, hash or path can reach the output.
"""

import math
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Set
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from chestxpg.enums import Assertion, ConceptStatus, FailureCode, Outcome, Side, Zone
from chestxpg.executor.runners import (
    NOT_SEEN,
    PROBE_TEMPLATE_PREFIX,
    TARGETED_FIELDS,
    ZOOM_TEMPLATE_PREFIX,
    ParseIssue,
    recorded_placeholders,
    replay_region_reply,
    replay_targeted_reply,
    reply_issue,
)
from chestxpg.state.models import FinalCheckResult
from chestxpg.tracing import CallRecord, RunLog, RunLogError, load_run
from chestxpg.validation import (
    DEFAULT_ARM_TEMPLATE_MANIFEST,
    DEFAULT_TEMPLATE_MANIFEST,
    load_arm_template_ids,
    load_template_ids,
)
from chestxpg.vocab.vocabulary import Vocabulary

UNKNOWN_NODE = "(unknown node)"
UNLISTED_TEMPLATE = "(unlisted template)"
UNKNOWN_CONCEPT = "(unknown concept)"
INVALID_VALUE = "(invalid)"
NOT_ADMISSIBLE = "(not admissible)"
NO_SUGGESTION = "(none)"
UNKNOWN_CHECK = "(unknown check)"
PROCEED = "proceed"
CALL, ITEM = "call", "item"


class DiagnosticsError(Exception):
    """The run cannot be diagnosed. The message names no path and no logged value."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Stats(_Model):
    n: int
    mean: float | None
    median: float | None
    p95: float | None
    max: float | None


class RunInfo(_Model):
    arm: str
    split: str
    studies: int
    calls: int
    decisions: int
    log_problems: int


class CallRow(_Model):
    node: str
    node_type: str
    template: str
    calls: int
    status: dict[str, int]
    latency_s: Stats
    tokens_in_mean: float | None
    tokens_out_mean: float | None


class FailureRow(_Model):
    level: str  # "call": the whole call failed; "item": one item was dropped
    node: str
    template: str
    reason: str
    field: str | None
    count: int


class EnumRow(_Model):
    node: str
    concept: str
    field: str  # assertion, side, zone or answer
    value: str
    count: int


class DecisionRow(_Model):
    node: str
    visits: int
    guidance_calls: int
    guidance_fail: int
    advice_discarded: int
    invalid_choice: int
    chosen: dict[str, int]
    suggested: dict[str, int]


class NodeShare(_Model):
    entries: int
    other: int


class OtherRate(_Model):
    entries: int
    other: int
    rate: float | None
    by_node: dict[str, NodeShare]


class StudyCounts(_Model):
    studies: int
    by_check: dict[str, int]


class FloorCounts(_Model):
    studies: int
    by_node: dict[str, int]


class Timing(_Model):
    study_wall_clock_s: Stats
    calls_per_study: Stats
    latency_s: Stats


class Diagnostics(_Model):
    run: RunInfo
    calls: list[CallRow]
    parse_failures: list[FailureRow]
    enums: list[EnumRow]
    decisions: list[DecisionRow]
    other: OtherRate
    concept_unmapped: dict[str, int]
    final_check_failed: StudyCounts
    budget_floor: FloorCounts
    timing: Timing


def stats(values: Iterable[float]) -> Stats:
    data = sorted(values)
    if not data:
        return Stats(n=0, mean=None, median=None, p95=None, max=None)
    rank = max(math.ceil(0.95 * len(data)) - 1, 0)  # nearest-rank p95
    return Stats(
        n=len(data),
        mean=statistics.fmean(data),
        median=statistics.median(data),
        p95=data[rank],
        max=data[-1],
    )


class _Names:
    """The closed sets, and the placeholder for anything outside them."""

    def __init__(self, run: RunLog, vocabulary: Vocabulary, templates: Set[str]) -> None:
        self.node_types = {node: kind.value for node, kind in run.manifest.node_types.items()}
        self.templates = templates
        self.concepts = set(vocabulary.concept_ids())
        self.checks = set(FinalCheckResult.model_fields)
        self.fields = _schema_fields(vocabulary)

    def node(self, value: str | None) -> str:
        return value if value is not None and value in self.node_types else UNKNOWN_NODE

    def template(self, value: str) -> str:
        return value if value in self.templates else UNLISTED_TEMPLATE

    def concept(self, value: str) -> str:
        return value if value in self.concepts else UNKNOWN_CONCEPT

    def field(self, value: str | None) -> str | None:
        return value if value is None or value in self.fields else INVALID_VALUE

    def check(self, value: str) -> str:
        return value if value in self.checks else UNKNOWN_CHECK

    def action(self, value: str | None, admissible: Iterable[str]) -> str:
        if value is None:
            return NO_SUGGESTION
        allowed = {a for a in admissible if a == PROCEED or a in self.node_types}
        return value if value in allowed else NOT_ADMISSIBLE


def _schema_fields(vocabulary: Vocabulary) -> set[str]:
    """Every property name of the vocabulary's region schemas and of the targeted answer."""
    names: set[str] = {"findings", "yes_no", *TARGETED_FIELDS}
    for region in vocabulary.region_ids():
        schema = vocabulary.region_output_schema([region], crop_side=None)
        for key in ("findings", "yes_no"):
            for branch in schema["properties"][key].get("items", {}).get("anyOf", []):
                names |= set(branch.get("properties", {}))
    return names


def _value(value: Any, allowed: Set[str]) -> str:
    return value if isinstance(value, str) and value in allowed else INVALID_VALUE


ASSERTIONS = frozenset(a.value for a in Assertion)
SIDES = frozenset(s.value for s in Side)
ZONES = frozenset(z.value for z in Zone)


def default_template_ids() -> frozenset[str]:
    return frozenset(
        load_template_ids(DEFAULT_TEMPLATE_MANIFEST)
        | load_arm_template_ids(DEFAULT_ARM_TEMPLATE_MANIFEST).all
    )


def diagnose(
    run_dir: Path, vocabulary: Vocabulary, template_ids: Set[str] | None = None
) -> Diagnostics:
    """The run's diagnostics. Raises `DiagnosticsError` if the run cannot be read or its
    vocabulary is not `vocabulary`."""
    try:
        run = load_run(run_dir)
    except (RunLogError, OSError, ValueError):
        raise DiagnosticsError("the run folder cannot be read as a run") from None
    if run.manifest.vocabulary_sha256 != vocabulary.sha256:
        raise DiagnosticsError("the vocabulary is not the run's: its SHA-256 differs")
    names = _Names(run, vocabulary, template_ids or default_template_ids())
    return Diagnostics(
        run=RunInfo(
            arm=run.manifest.arm.value,
            split=run.manifest.split.value,
            studies=len(run.studies),
            calls=len(run.calls),
            decisions=len(run.decisions),
            log_problems=len(run.problems),
        ),
        calls=_calls(run, names),
        parse_failures=_parse_failures(run, vocabulary, names),
        enums=_enums(run, vocabulary, names),
        decisions=_decisions(run, names),
        other=_other(run, vocabulary, names),
        concept_unmapped=_by_node(run, FailureCode.CONCEPT_UNMAPPED, names),
        final_check_failed=_final_check_failed(run, names),
        budget_floor=_budget_floor(run, names),
        timing=Timing(
            study_wall_clock_s=stats(
                s.totals.wall_clock_s for s in run.studies if s.totals.wall_clock_s is not None
            ),
            calls_per_study=stats(float(s.totals.calls) for s in run.studies),
            latency_s=stats(c.latency_s for c in run.calls),
        ),
    )


def _calls(run: RunLog, names: _Names) -> list[CallRow]:
    groups: dict[tuple[str, str], list[CallRecord]] = defaultdict(list)
    for call in run.calls:
        groups[(names.node(call.node_id), names.template(call.template_id))].append(call)
    rows = []
    for (node, template), calls in groups.items():
        statuses = Counter(c.status.value for c in calls)
        rows.append(
            CallRow(
                node=node,
                node_type=names.node_types.get(node, UNKNOWN_NODE),
                template=template,
                calls=len(calls),
                status={o.value: statuses.get(o.value, 0) for o in Outcome},
                latency_s=stats(c.latency_s for c in calls),
                tokens_in_mean=statistics.fmean(c.tokens_in for c in calls),
                tokens_out_mean=statistics.fmean(c.tokens_out for c in calls),
            )
        )
    return rows


def _issues_of(
    call: CallRecord, vocabulary: Vocabulary, placeholders: frozenset[str]
) -> tuple[ParseIssue | None, list[ParseIssue]]:
    """(why the call failed, the issues of its dropped items)."""
    raw, parsed, status = call.raw_output, call.parsed_output, call.status
    region = replay_region_reply(
        vocabulary, call.template_id, raw, parsed, status, other_placeholders=placeholders
    )
    if region is not None:
        return region.call_issue, region.issues
    if call.template_id.startswith((ZOOM_TEMPLATE_PREFIX, PROBE_TEMPLATE_PREFIX)):
        return replay_targeted_reply(raw, parsed, status), []
    return reply_issue(raw, parsed, status), []


def _parse_failures(run: RunLog, vocabulary: Vocabulary, names: _Names) -> list[FailureRow]:
    placeholders = recorded_placeholders(run.manifest.config)
    counts: Counter[tuple[str, str, str, str, str | None]] = Counter()
    for call in run.calls:
        if names.template(call.template_id) == UNLISTED_TEMPLATE:
            # an unlisted template is not replayed: its reply is counted, not read
            issue = reply_issue(call.raw_output, call.parsed_output, call.status)
            items: list[ParseIssue] = []
        else:
            issue, items = _issues_of(call, vocabulary, placeholders)
        node, template = names.node(call.node_id), names.template(call.template_id)
        if issue is not None:
            counts[(CALL, node, template, issue.kind.value, names.field(issue.field))] += 1
        for item in items:
            counts[(ITEM, node, template, item.kind.value, names.field(item.field))] += 1
    return [
        FailureRow(level=level, node=node, template=template, reason=reason, field=field, count=n)
        for (level, node, template, reason, field), n in counts.items()
    ]


def _enums(run: RunLog, vocabulary: Vocabulary, names: _Names) -> list[EnumRow]:
    counts: Counter[tuple[str, str, str, str]] = Counter()
    for call in run.calls:
        if call.status is not Outcome.OK or names.template(call.template_id) == UNLISTED_TEMPLATE:
            continue
        node = names.node(call.node_id)
        region = replay_region_reply(
            vocabulary,
            call.template_id,
            call.raw_output,
            call.parsed_output,
            call.status,
            other_placeholders=recorded_placeholders(run.manifest.config),
        )
        if region is not None:
            for answer in region.answers:
                concept = names.concept(answer.concept)
                if answer.from_yes_no:
                    counts[(node, concept, "answer", answer.assertion.value)] += 1
                    continue
                counts[(node, concept, "assertion", answer.assertion.value)] += 1
                counts[(node, concept, "side", answer.side.value)] += 1
                counts[(node, concept, "zone", answer.zone.value)] += 1
            for _, concept_id in region.not_seen:  # the checklist value (2026-11-23)
                counts[(node, names.concept(concept_id), "assertion", NOT_SEEN)] += 1
            continue
        for prefix in (ZOOM_TEMPLATE_PREFIX, PROBE_TEMPLATE_PREFIX):
            if call.template_id.startswith(prefix) and isinstance(call.parsed_output, dict):
                concept = names.concept(call.template_id.removeprefix(prefix))
                parsed = call.parsed_output
                counts[
                    (node, concept, "assertion", _value(parsed.get("assertion"), ASSERTIONS))
                ] += 1
                if parsed.get("side") is not None:
                    counts[(node, concept, "side", _value(parsed.get("side"), SIDES))] += 1
    return [
        EnumRow(node=node, concept=concept, field=field, value=value, count=n)
        for (node, concept, field, value), n in counts.items()
    ]


def _decisions(run: RunLog, names: _Names) -> list[DecisionRow]:
    rows: dict[str, dict[str, Any]] = {}
    for decision in run.decisions:
        node = names.node(decision.decision_node)
        row = rows.setdefault(
            node, {"visits": 0, "guidance_calls": 0, "chosen": Counter(), "suggested": Counter()}
        )
        row["visits"] += 1
        row["guidance_calls"] += decision.guidance_input_hash is not None
        row["chosen"][names.action(decision.chosen_action, decision.admissible)] += 1
        row["suggested"][names.action(decision.suggested_action, decision.admissible)] += 1
    failures = _failure_counts(run, names)
    return [
        DecisionRow(
            node=node,
            visits=row["visits"],
            guidance_calls=row["guidance_calls"],
            guidance_fail=failures[(FailureCode.GUIDANCE_FAIL, node)],
            advice_discarded=failures[(FailureCode.ADVICE_DISCARDED, node)],
            invalid_choice=failures[(FailureCode.INVALID_CHOICE, node)],
            chosen=dict(row["chosen"]),
            suggested=dict(row["suggested"]),
        )
        for node, row in rows.items()
    ]


def _failure_counts(run: RunLog, names: _Names) -> Counter[tuple[FailureCode, str]]:
    counts: Counter[tuple[FailureCode, str]] = Counter()
    for study in run.studies:
        for failure in study.final_state.failures:
            counts[(failure.code, names.node(failure.node_id))] += 1
    return counts


def _by_node(run: RunLog, code: FailureCode, names: _Names) -> dict[str, int]:
    return {node: n for (c, node), n in _failure_counts(run, names).items() if c is code}


def _other(run: RunLog, vocabulary: Vocabulary, names: _Names) -> OtherRate:
    other_ids = {
        c for c in vocabulary.concept_ids() if vocabulary.concept(c).status is ConceptStatus.OTHER
    }
    entries: Counter[str] = Counter()
    other: Counter[str] = Counter()
    for study in run.studies:
        for entry in study.final_state.evidence:
            node = names.node(entry.source_node)
            entries[node] += 1
            other[node] += entry.concept in other_ids
    total, total_other = sum(entries.values()), sum(other.values())
    return OtherRate(
        entries=total,
        other=total_other,
        rate=total_other / total if total else None,
        by_node={n: NodeShare(entries=entries[n], other=other[n]) for n in entries},
    )


def _final_check_failed(run: RunLog, names: _Names) -> StudyCounts:
    by_check: Counter[str] = Counter()
    studies = 0
    for study in run.studies:
        failed = [f for f in study.final_state.failures if f.code is FailureCode.FINAL_CHECK_FAILED]
        studies += bool(failed)
        for failure in failed:
            for name in failure.detail.split(","):
                by_check[names.check(name.strip())] += 1
    return StudyCounts(studies=studies, by_check=dict(by_check))


def _budget_floor(run: RunLog, names: _Names) -> FloorCounts:
    by_node: Counter[str] = Counter()
    studies = 0
    for study in run.studies:
        floors = [f for f in study.final_state.failures if f.code is FailureCode.BUDGET_FLOOR]
        studies += bool(floors)
        for failure in floors:
            by_node[names.node(failure.node_id)] += 1
    return FloorCounts(studies=studies, by_node=dict(by_node))
