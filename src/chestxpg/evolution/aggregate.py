"""The aggregator: Σ, the refiner's only view of how a graph fails (spec v0.8 §7.2; decision
0024). Code only, text-free: concept, label, region and node IDs and counts; never report or
reference text, study IDs or hashes, OTHER free text or image content.

Errors are the gate evaluator's per-label disagreements under the gate rule (§7.5):
- a **false finding** is attributed to the `source_node` of every final evidence entry that
  states a concept the label maps to (a merged entry through its `derived_from` entries); if
  no such entry exists the error is `untraced`;
- a **missed finding** is attributed to the owner region of each concept the label maps to,
  once per owner; a label with several owners is flagged `multi_owner`.

Check effects are observational (DRAFT(spec§10.2): help/harm defined here as below; the spec
names the measure only): a visit of an optional node *acts* when its step adds an entry,
changes an entry's assertion or side, or adds support that disagrees with an entry; an acting
visit is `then_correct` when no gate label of the concepts it acted on is an error in the
final report, `then_error` otherwise.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from chestxpg.evaluation.labels import GATE_RULE, LABEL_EVALUATOR
from chestxpg.graph.models import Graph, NodeType
from chestxpg.state.models import EvidenceEntry, State
from chestxpg.tracing.measures import FINDING_ASSERTIONS, measure_log
from chestxpg.tracing.reader import RunLog
from chestxpg.tracing.records import StepKind, StepRecord
from chestxpg.validation import OPTIONAL_TYPES, TRIGGERS
from chestxpg.vocab.vocabulary import Vocabulary

UNTRACED = "untraced"
PROCEED = "proceed"
SCORES_FILE = "scores.jsonl"
_FALSE, _MISSED = "false_finding", "missed_finding"
_MEASURE = {_FALSE: "false_findings", _MISSED: "missed_findings"}


class AggregateError(ValueError):
    pass


@dataclass(frozen=True)
class StudyErrors:
    """One study's gate errors: the labels it states falsely and the labels it misses."""

    false: frozenset[str] = field(default_factory=frozenset)
    missed: frozenset[str] = field(default_factory=frozenset)


class _Sigma(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ErrorCell(_Sigma):
    category: str  # false_finding or missed_finding
    where: str  # a node ID (false findings), an owner region (missed), or "untraced"
    label: str
    count: int
    per_study: float
    multi_owner: bool = False


class EdgeUsage(_Sigma):
    edge: str  # "<source> -> <target>"
    relation: str
    admissible: int  # OPTION: decisions where it was admissible
    chosen: int  # OPTION: chosen; TRIGGERS: fired
    refused_at_reserve: int


class GuidanceUsage(_Sigma):
    decision_node: str
    decisions: int
    guidance_calls: int
    suggested: dict[str, int]
    followed: int  # chosen = suggested
    with_suggestion: int
    discarded: int


class CheckEffect(_Sigma):
    node: str
    type: str
    visits: int
    acted: int
    then_correct: int
    then_error: int


class Statistics(_Sigma):
    studies: int
    errors: list[ErrorCell]  # non-zero cells only
    errors_total: dict[str, int]
    edges: list[EdgeUsage]
    guidance: list[GuidanceUsage]
    checks: list[CheckEffect]
    conflicts: dict[str, int]  # handled conflicts by type
    advisory_conflicts: dict[str, int]
    not_assessed: dict[str, int]  # studies with the region not assessed
    other_entries: int
    final_check_failed: int
    failures_by_node: dict[str, dict[str, int]]
    budget_floor_by_trigger: dict[str, int]
    calls_per_study: float | None
    calls_per_node: dict[str, float | None]


def read_gate_errors(score_dir: Path) -> dict[str, StudyErrors]:
    """Per study hash, the gate-rule errors of the label evaluator's rows in `score_dir`."""
    path = score_dir / SCORES_FILE
    out: dict[str, StudyErrors] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        row = json.loads(line)
        if row.get("evaluator") != LABEL_EVALUATOR:
            continue
        labels: dict[str, set[str]] = {_FALSE: set(), _MISSED: set()}
        for key, value in row["measures"].items():
            for kind, measure in _MEASURE.items():
                prefix = f"{GATE_RULE}.{measure}."
                if key.startswith(prefix) and value == 1:
                    labels[kind].add(key.removeprefix(prefix))
        if row["study_hash"] in out:
            raise AggregateError(f"{path.name}: line {number}: a study is scored twice")
        out[row["study_hash"]] = StudyErrors(frozenset(labels[_FALSE]), frozenset(labels[_MISSED]))
    return out


def _sources(entry: EvidenceEntry, by_id: Mapping[str, EvidenceEntry], depth: int = 0) -> set[str]:
    if not entry.derived_from or depth > len(by_id):
        return {entry.source_node}
    nodes: set[str] = set()
    for parent_id in entry.derived_from:
        parent = by_id.get(parent_id)
        nodes |= {UNTRACED} if parent is None else _sources(parent, by_id, depth + 1)
    return nodes


def _stated(state: State) -> list[EvidenceEntry]:
    return [e for e in state.evidence if e.assertion in FINDING_ASSERTIONS]


def _acted_concepts(step: StepRecord) -> set[str]:
    delta = step.delta
    acted = {e.concept for e in delta.evidence_added}
    for change in delta.evidence_changed:
        before, after = change.before, change.after
        new_support = after.support[len(before.support) :]
        if (before.assertion, before.side) != (after.assertion, after.side) or any(
            s.agrees is False for s in new_support
        ):
            acted.add(after.concept)
    return acted


def aggregate(
    run: RunLog,
    graph: Graph,
    vocabulary: Vocabulary,
    errors: Mapping[str, StudyErrors],
) -> Statistics:
    """Σ of one run of `graph` (all studies must be scored)."""
    studies = run.studies
    if not studies:
        raise AggregateError("the run has no studies")
    missing = {s.study_hash for s in studies} - set(errors)
    if missing:
        raise AggregateError(f"{len(missing)} studies of the run have no gate scores")
    inverse = vocabulary.inverse_map(LABEL_EVALUATOR)
    labels_of: dict[str, set[str]] = defaultdict(set)
    for label, concepts in inverse.items():
        for concept in concepts:
            labels_of[concept].add(label)
    n = len(studies)

    cells: Counter[tuple[str, str, str]] = Counter()
    multi: set[str] = set()
    for record in studies:
        study_errors = errors[record.study_hash]
        stated = _stated(record.final_state)
        by_id = {e.entry_id: e for e in record.final_state.evidence}
        for label in study_errors.false:
            mapped = set(inverse.get(label, []))
            nodes = set().union(*(_sources(e, by_id) for e in stated if e.concept in mapped))
            for node in nodes or {UNTRACED}:
                cells[(_FALSE, node, label)] += 1
        for label in study_errors.missed:
            owners = {
                vocabulary.concept(c).owner_region or UNTRACED for c in inverse.get(label, [])
            }
            if len(owners) > 1:
                multi.add(label)
            for owner in owners or {UNTRACED}:
                cells[(_MISSED, owner, label)] += 1
    error_cells = [
        ErrorCell(
            category=cat,
            where=where,
            label=label,
            count=count,
            per_study=count / n,
            multi_owner=cat == _MISSED and label in multi,
        )
        for (cat, where, label), count in sorted(cells.items())
    ]
    totals = {
        _FALSE: sum(len(errors[s.study_hash].false) for s in studies),
        _MISSED: sum(len(errors[s.study_hash].missed) for s in studies),
    }

    summary = measure_log(run, vocabulary=vocabulary)
    if len(summary.groups) != 1:
        raise AggregateError("the run must hold one arm and graph")
    (group,) = summary.groups
    floors = {k: c.total for k, c in group.budget_floor_by_trigger.items()}

    admissible: Counter[tuple[str, str]] = Counter()
    chosen: Counter[tuple[str, str]] = Counter()
    for d in run.decisions:
        for action in d.admissible:
            admissible[(d.decision_node, action)] += 1
        chosen[(d.decision_node, d.chosen_action)] += 1
    triggers = {(e.source, e.target) for e in graph.edges if e.relation == TRIGGERS}
    fired: Counter[tuple[str, str]] = Counter()
    for record in studies:
        for before, after in zip(record.path, record.path[1:], strict=False):
            if (before.node_id, after.node_id) in triggers:
                fired[(before.node_id, after.node_id)] += 1
    optional = {n.id: n.type for n in graph.nodes if n.type in OPTIONAL_TYPES}
    edges = []
    for e in graph.edges:
        if e.target not in optional:
            continue
        key = (e.source, e.target)
        triggered = e.relation == TRIGGERS
        edges.append(
            EdgeUsage(
                edge=f"{e.source} -> {e.target}",
                relation=e.relation,
                admissible=0 if triggered else admissible[key],
                chosen=fired[key] if triggered else chosen[key],
                refused_at_reserve=floors.get(f"{e.source} -> {e.target}", 0),
            )
        )

    guidance = []
    for node in sorted({d.decision_node for d in run.decisions}):
        ds = [d for d in run.decisions if d.decision_node == node]
        guided = [d for d in ds if d.guidance_input_hash is not None]
        suggested = [d for d in guided if d.suggested_action is not None]
        guidance.append(
            GuidanceUsage(
                decision_node=node,
                decisions=len(ds),
                guidance_calls=len(guided),
                suggested=dict(Counter(str(d.suggested_action) for d in suggested)),
                followed=sum(d.chosen_action == d.suggested_action for d in suggested),
                with_suggestion=len(suggested),
                discarded=sum(d.discarded for d in guided),
            )
        )

    checks = _check_effects(run.steps or [], optional, labels_of, errors)

    return Statistics(
        studies=n,
        errors=error_cells,
        errors_total=totals,
        edges=edges,
        guidance=guidance,
        checks=checks,
        conflicts={k: c.total for k, c in group.conflicts_handled.items()},
        advisory_conflicts={k: c.total for k, c in group.conflicts_advisory.items()},
        not_assessed={r: rate.numerator for r, rate in group.not_assessed_by_region.items()},
        other_entries=group.other_rate.numerator,
        final_check_failed=group.final_check_failed.numerator,
        failures_by_node={
            node: {code: c.total for code, c in codes.items() if c.total}
            for node, codes in group.failures_by_node.items()
        },
        budget_floor_by_trigger=floors,
        calls_per_study=group.calls_per_study.mean,
        calls_per_node={node: cost.calls_per_study for node, cost in group.per_node.items()},
    )


def _check_effects(
    steps: Iterable[StepRecord],
    optional: Mapping[str, NodeType],
    labels_of: Mapping[str, set[str]],
    errors: Mapping[str, StudyErrors],
) -> list[CheckEffect]:
    visits: Counter[str] = Counter()
    acted: Counter[str] = Counter()
    correct: Counter[str] = Counter()
    for step in steps:
        node_id = step.node_id
        if step.kind is not StepKind.NODE or node_id is None or node_id not in optional:
            continue
        visits[node_id] += 1
        concepts = _acted_concepts(step)
        if not concepts:
            continue
        acted[node_id] += 1
        final = errors[step.study_hash]
        wrong = final.false | final.missed
        if not any(labels_of.get(c, set()) & wrong for c in concepts):
            correct[node_id] += 1
    return [
        CheckEffect(
            node=node,
            type=node_type.value,
            visits=visits[node],
            acted=acted[node],
            then_correct=correct[node],
            then_error=acted[node] - correct[node],
        )
        for node, node_type in sorted(optional.items())
    ]
