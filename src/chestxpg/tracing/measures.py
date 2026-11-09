"""Process-measure summary of a run directory (spec §10.2; decisions 0005, 0007, 0010, 0011).

`summarize(run_dir)` reads the run, groups studies by (run, arm, graph) and writes
`summary.json` and `summary.md` next to the logs. Every rate keeps its numerator and
denominator; the denominators are recorded in decision 0011. Measures that need reference
text (errors, check or advice help/harm, the outcome contradiction rate) are out of scope.
"""

import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from chestxpg.enums import Arm, Assertion, FailureCode, RegionStatus, Side, Split
from chestxpg.graph.io import canonical_bytes, write_atomic
from chestxpg.graph.models import NodeType
from chestxpg.state.models import (
    ADVISORY_CONFLICT_TYPES,
    CERTAINTY_MISMATCH,
    OTHER_CONCEPT_ID,
    EvidenceEntry,
    FailureRecord,
    FinalCheckResult,
    ForcedTemplateCause,
    SentenceKind,
    State,
    StudyNormal,
)
from chestxpg.state.rules import unanswered_pertinent_negatives
from chestxpg.tracing.errors import TracingError
from chestxpg.tracing.reader import LogProblem, RunLog, load_run
from chestxpg.tracing.records import (
    BACKEND_KIND,
    BackendKind,
    CallRecord,
    DecisionRecord,
    StudyRecord,
)
from chestxpg.tracing.writers import MANIFEST_FILE
from chestxpg.vocab.errors import VocabularyError
from chestxpg.vocab.vocabulary import Vocabulary

SUMMARY_JSON = "summary.json"
SUMMARY_MD = "summary.md"
# Version of the summary.json format; the runs it reads may be log schema 1 or 2.
SUMMARY_SCHEMA: Literal[1] = 1
UNKNOWN_CAUSE = "unknown"
# `failures_by_node` key of failures logged with no node (e.g. `system_fail` after a rerun)
STUDY_LEVEL = "(study level)"
# assertions a finding sentence states (as the writer, decision 0010)
FINDING_ASSERTIONS = (
    Assertion.PRESENT_DEFINITE,
    Assertion.PRESENT_PROBABLE,
    Assertion.INDETERMINATE,
)
# Legacy logs (no FailureRecord.cause): the cause inferred from the failing node's type.
_CAUSE_BY_NODE_TYPE = {
    NodeType.FINAL_CHECK: ForcedTemplateCause.FINAL_CHECK.value,
    NodeType.GENERATE_REPORT: ForcedTemplateCause.WRITER.value,
}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Rate(_Model):
    numerator: int
    denominator: int
    value: float | None  # None when the denominator is 0

    @classmethod
    def of(cls, numerator: int, denominator: int) -> "Rate":
        value = numerator / denominator if denominator else None
        return cls(numerator=numerator, denominator=denominator, value=value)


class Stats(_Model):
    """Over studies: n values, their total, mean, median and maximum (None when n is 0)."""

    n: int
    total: float | None
    mean: float | None
    median: float | None
    max: float | None

    @classmethod
    def of(cls, values: Sequence[float]) -> "Stats":
        if not values:
            return cls(n=0, total=None, mean=None, median=None, max=None)
        return cls(
            n=len(values),
            total=float(sum(values)),
            mean=float(statistics.fmean(values)),
            median=float(statistics.median(values)),
            max=float(max(values)),
        )


class CodeCount(_Model):
    """Occurrences, mean per study, and studies with at least one."""

    total: int
    per_study: float | None
    studies: Rate


class ConflictCount(_Model):
    total: int
    by_status: dict[str, int]


class NodeCost(_Model):
    calls: int
    tokens_in: int
    tokens_out: int
    latency_s: float
    calls_per_study: float | None


class GroupKey(_Model):
    run_id: str
    arm: Arm
    graph_id: str


class GroupMeasures(_Model):
    key: GroupKey
    n_studies: int
    region_coverage: Rate
    not_assessed_by_region: dict[str, Rate]
    limitation_sentence_rate: Rate
    limitation_sentences_per_study: Stats
    traceability_structural: Rate
    traceability_verified: Rate
    other_rate: Rate
    studies_with_other: Rate
    # OTHER text naming an active concept (V7-9, B2.8); None and empty without a vocabulary
    other_naming_active: Rate | None  # such entries / OTHER entries
    studies_with_other_naming_active: Rate | None
    other_naming_active_by_region: dict[str, CodeCount]  # every vocabulary region
    unanswered_pertinent_negatives: Rate | None  # None without a vocabulary
    studies_with_unanswered: Rate | None
    failures_by_code: dict[str, CodeCount]
    failures_by_node: dict[str, dict[str, CodeCount]]  # codes that occur at the node (B2.17)
    budget_floor_by_decision_node: dict[str, CodeCount]  # every DECIDE node decided at
    budget_floor_by_trigger: dict[str, CodeCount]  # "<triggering node> -> <target>"
    decide_visits: dict[str, int]  # per DECIDE node, final attempts (per-visit rates)
    forced_template_by_cause: dict[str, CodeCount]
    template_check_failed: Rate  # over studies with a forced template (B2.25)
    template_check_failed_by_check: dict[str, int]
    certainty_mismatch: CodeCount
    side_inconsistency: Rate  # cross-region (B2.25)
    side_inconsistency_by_concept: dict[str, Rate]
    conflicts_advisory: dict[str, ConflictCount]
    conflicts_handled: dict[str, ConflictCount]
    advice_adherence: Rate
    discarded_advice: Rate
    guidance_call_rate: Rate  # decisions with a guidance call / decisions (B2.17)
    guidance_calls_per_study: Stats
    calls_per_study: Stats
    tokens_in_per_study: Stats
    tokens_out_per_study: Stats
    latency_s_per_study: Stats
    gpu_seconds_per_study: Stats
    wall_clock_s_per_study: Stats  # over studies that logged it (B2.15)
    per_node: dict[str, NodeCost]
    report_words: Stats
    report_sentences: Stats
    study_normal: dict[str, int]


class MeasureSummary(_Model):
    log_schema: Literal[1] = SUMMARY_SCHEMA
    run_id: str
    backend_kind: BackendKind | None = None  # None: not recorded in the manifest config
    smoke_test: bool = False  # a SMOKE-split run, measured only on request (decision 0016)
    vocabulary_checked: bool
    problems: list[LogProblem]
    groups: list[GroupMeasures]


def measure_log(
    run: RunLog, *, vocabulary: Vocabulary | None = None, allow_smoke: bool = False
) -> MeasureSummary:
    """Process measures of a loaded run; nothing is written.

    With `vocabulary` (whose hash must match the manifest), the unanswered pertinent-negative
    rate is computed too. Raises `TracingError("vocabulary_mismatch")` for a vocabulary that
    is not the run's, and `TracingError("smoke_run")` for a smoke-test run (split SMOKE)
    unless `allow_smoke`: its numbers come from placeholder templates and are not results.
    """
    smoke = run.manifest.split is Split.SMOKE
    if smoke and not allow_smoke:
        raise TracingError(
            "smoke_run",
            f"run {run.manifest.run_id} is a smoke test (split SMOKE): its measures are not "
            "results; ask for them explicitly (allow_smoke, --allow-smoke)",
        )
    if vocabulary is not None:
        _check_vocabulary(run, vocabulary)
    backend_kind, kind_problems = _backend_kind(run)
    return MeasureSummary(
        run_id=run.manifest.run_id,
        backend_kind=backend_kind,
        smoke_test=smoke,
        vocabulary_checked=vocabulary is not None,
        problems=[*run.problems, *kind_problems],
        groups=[_group(key, studies, run, vocabulary) for key, studies in _grouped(run)],
    )


def measure_run(
    run_dir: Path, *, vocabulary: Vocabulary | None = None, allow_smoke: bool = False
) -> MeasureSummary:
    """`measure_log` of `run_dir`; reads only (the reviewer API, decision 0013). Raises
    `RunLogError` for an unreadable run."""
    return measure_log(load_run(run_dir), vocabulary=vocabulary, allow_smoke=allow_smoke)


def summarize(
    run_dir: Path, *, vocabulary: Vocabulary | None = None, allow_smoke: bool = False
) -> MeasureSummary:
    """`measure_run`, also written as `summary.json` and `summary.md` in `run_dir`.

    Raises `RunLogError` for an unreadable run and `TracingError("vocabulary_mismatch")` for
    a vocabulary that is not the run's.
    """
    summary = measure_run(run_dir, vocabulary=vocabulary, allow_smoke=allow_smoke)
    write_atomic(run_dir / SUMMARY_JSON, canonical_bytes(summary.model_dump(mode="json")))
    write_atomic(run_dir / SUMMARY_MD, render_markdown(summary).encode("utf-8"))
    return summary


def _backend_kind(run: RunLog) -> tuple[BackendKind | None, list[LogProblem]]:
    """The manifest's `backend_kind`; an unknown value is a log problem, never a guess."""
    raw = run.manifest.config.get(BACKEND_KIND)
    if raw is None:
        return None, []
    try:
        return BackendKind(raw), []
    except ValueError:
        problem = LogProblem(
            file=MANIFEST_FILE,
            line=1,
            message=f"unknown {BACKEND_KIND} {raw!r}; expected one of "
            f"{[k.value for k in BackendKind]}",
        )
        return None, [problem]


def _check_vocabulary(run: RunLog, vocabulary: Vocabulary) -> None:
    try:
        actual = vocabulary.sha256
    except VocabularyError:
        actual = "<unhashed>"
    if actual != run.manifest.vocabulary_sha256:
        raise TracingError(
            "vocabulary_mismatch",
            f"vocabulary {actual[:12]}... is not the run's "
            f"({run.manifest.vocabulary_sha256[:12]}...)",
        )


def _grouped(run: RunLog) -> list[tuple[GroupKey, list[StudyRecord]]]:
    groups: dict[GroupKey, list[StudyRecord]] = defaultdict(list)
    for record in run.studies:
        groups[GroupKey(run_id=record.run_id, arm=record.arm, graph_id=record.graph_id)].append(
            record
        )
    return sorted(groups.items(), key=lambda item: (item[0].run_id, item[0].arm, item[0].graph_id))


def _group(
    key: GroupKey, studies: list[StudyRecord], run: RunLog, vocabulary: Vocabulary | None
) -> GroupMeasures:
    states = [s.final_state for s in studies]
    hashes = {s.study_hash for s in studies}
    calls = [
        c for c in run.calls if (c.run_id, c.arm, c.graph_id) == (key.run_id, key.arm, key.graph_id)
    ]
    decisions = [d for d in run.decisions if d.run_id == key.run_id and d.study_hash in hashes]
    n = len(states)
    reports = [s.report for s in states if s.report is not None]
    unanswered, with_unanswered = _unanswered(states, vocabulary)
    advisory, handled = _conflicts(states)
    inconsistent = [_side_inconsistent(s) for s in states]
    naming, studies_naming, naming_by_region = _other_naming_active(states, vocabulary)
    return GroupMeasures(
        key=key,
        n_studies=n,
        region_coverage=_coverage(states),
        not_assessed_by_region=_not_assessed_by_region(states),
        limitation_sentence_rate=_limitation_rate(states),
        limitation_sentences_per_study=Stats.of([_limitation_count(s) for s in states]),
        traceability_structural=_traceability(states, verified=False),
        traceability_verified=_traceability(states, verified=True),
        other_rate=_other_rate(states),
        studies_with_other=Rate.of(sum(any(_is_other(e) for e in _own(s)) for s in states), n),
        other_naming_active=naming,
        studies_with_other_naming_active=studies_naming,
        other_naming_active_by_region=naming_by_region,
        unanswered_pertinent_negatives=unanswered,
        studies_with_unanswered=with_unanswered,
        failures_by_code={
            code.value: _code_count([[f for f in s.failures if f.code is code] for s in states])
            for code in FailureCode
        },
        failures_by_node=_failures_by_node(states),
        budget_floor_by_decision_node=_budget_floor_by_decision_node(states, decisions),
        budget_floor_by_trigger=_budget_floor_by_trigger(states, decisions),
        decide_visits=_decide_visits(states, decisions),
        forced_template_by_cause=_forced_template(states, run),
        template_check_failed=_template_check_failed(states),
        template_check_failed_by_check=_template_checks_by_name(states),
        certainty_mismatch=_code_count(
            [[c for c in s.conflicts if c.type == CERTAINTY_MISMATCH] for s in states]
        ),
        side_inconsistency=Rate.of(sum(bool(c) for c in inconsistent), n),
        side_inconsistency_by_concept={
            concept: Rate.of(sum(concept in c for c in inconsistent), n)
            for concept in sorted(set().union(*inconsistent))
        },
        conflicts_advisory=advisory,
        conflicts_handled=handled,
        advice_adherence=_adherence(decisions),
        discarded_advice=_discarded(decisions),
        guidance_call_rate=_guidance_call_rate(decisions),
        guidance_calls_per_study=Stats.of(
            [sum(_guided(d) for d in decisions if d.study_hash == s.study_hash) for s in studies]
        ),
        calls_per_study=Stats.of([s.totals.calls for s in studies]),
        tokens_in_per_study=Stats.of([s.totals.tokens_in for s in studies]),
        tokens_out_per_study=Stats.of([s.totals.tokens_out for s in studies]),
        latency_s_per_study=Stats.of([s.totals.latency_s for s in studies]),
        gpu_seconds_per_study=Stats.of(
            [s.totals.gpu_seconds for s in studies if s.totals.gpu_seconds is not None]
        ),
        wall_clock_s_per_study=Stats.of(
            [s.totals.wall_clock_s for s in studies if s.totals.wall_clock_s is not None]
        ),
        per_node=_per_node(calls, n),
        report_words=Stats.of([len(r.text.split()) for r in reports]),
        report_sentences=Stats.of([len(r.sentences) for r in reports]),
        study_normal=_study_normal(states),
    )


# -- coverage and limitation sentences (denominators: decision 0011) ---------------------


def _coverage(states: list[State]) -> Rate:
    """(study, region) pairs assessed or not_assessed / all pairs in the final state."""
    done = (RegionStatus.ASSESSED, RegionStatus.NOT_ASSESSED)
    pairs = [r.status for s in states for r in s.regions.values()]
    return Rate.of(sum(status in done for status in pairs), len(pairs))


def _not_assessed_by_region(states: list[State]) -> dict[str, Rate]:
    """Per region: studies where it is not_assessed / studies that have the region."""
    regions = sorted({region for s in states for region in s.regions})
    return {
        region: Rate.of(
            sum(
                s.regions[region].status is RegionStatus.NOT_ASSESSED
                for s in states
                if region in s.regions
            ),
            sum(region in s.regions for s in states),
        )
        for region in regions
    }


def _limitation_regions(state: State) -> set[str]:
    if state.report is None:
        return set()
    return {
        s.region
        for s in state.report.sentences
        if s.kind is SentenceKind.LIMITATION and s.region is not None
    }


def _limitation_rate(states: list[State]) -> Rate:
    """not_assessed (study, region) pairs with their limitation sentence / not_assessed pairs."""
    pairs = [
        (s, region)
        for s in states
        for region, r in s.regions.items()
        if r.status is RegionStatus.NOT_ASSESSED
    ]
    return Rate.of(sum(region in _limitation_regions(s) for s, region in pairs), len(pairs))


def _limitation_count(state: State) -> int:
    if state.report is None:
        return 0
    return sum(s.kind is SentenceKind.LIMITATION for s in state.report.sentences)


def _traceability(states: list[State], *, verified: bool) -> Rate:
    """Final-report sentences that are traced / all final-report sentences.

    Structural: the sentence cites entries (or, for a limitation sentence, a region).
    Verified: every cited entry exists in the evidence (or the region is not_assessed).
    """
    traced = total = 0
    for state in states:
        if state.report is None:
            continue
        evidence = {e.entry_id for e in state.evidence}
        for sentence in state.report.sentences:
            total += 1
            if sentence.kind is SentenceKind.LIMITATION:
                region = state.regions.get(sentence.region or "")
                ok = sentence.region is not None and (
                    not verified
                    or (region is not None and region.status is RegionStatus.NOT_ASSESSED)
                )
            else:
                ok = bool(sentence.entry_ids) and (
                    not verified or all(i in evidence for i in sentence.entry_ids)
                )
            traced += ok
    return Rate.of(traced, total)


# -- vocabulary-related rates -------------------------------------------------------------


def _own(state: State) -> list[EvidenceEntry]:
    """Evidence recorded from reads, not merged entries (which repeat their sources)."""
    return [e for e in state.evidence if not e.derived_from]


def _is_other(entry: EvidenceEntry) -> bool:
    return entry.concept == OTHER_CONCEPT_ID


def _other_rate(states: list[State]) -> Rate:
    """OTHER entries / all entries, merged entries excluded."""
    entries = [e for s in states for e in _own(s)]
    return Rate.of(sum(_is_other(e) for e in entries), len(entries))


def _other_naming_active(
    states: list[State], vocabulary: Vocabulary | None
) -> tuple[Rate | None, Rate | None, dict[str, CodeCount]]:
    """OTHER entries whose text names an active concept (a display name or synonym, as a
    whole word or phrase, any case): findings the aggregator cannot attribute but evaluators
    read (spec v0.7 §4.5, §10.2; V7-9). Such entries / OTHER entries, studies with one /
    studies, and per vocabulary region; None and empty without a vocabulary."""
    if vocabulary is None:
        return None, None, {}
    terms = sorted(
        {
            term.lower()
            for concept in map(vocabulary.concept, vocabulary.active_concept_ids())
            for term in [concept.display, *concept.synonyms]
            if term
        }
    )
    patterns = [re.compile(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])") for t in terms]
    others = [[e for e in _own(s) if _is_other(e)] for s in states]
    naming = [
        [e for e in found if any(p.search((e.other_text or "").lower()) for p in patterns)]
        for found in others
    ]
    by_region = {
        region: _code_count([[e for e in found if e.region == region] for found in naming])
        for region in vocabulary.region_ids()
    }
    return (
        Rate.of(sum(map(len, naming)), sum(map(len, others))),
        Rate.of(sum(map(bool, naming)), len(states)),
        by_region,
    )


def _unanswered(
    states: list[State], vocabulary: Vocabulary | None
) -> tuple[Rate | None, Rate | None]:
    """Unanswered yes/no questions / yes/no questions of assessed regions (decision 0005)."""
    if vocabulary is None:
        return None, None
    regions = set(vocabulary.region_ids())
    unanswered = asked = studies = 0
    for state in states:
        missing = sum(len(v) for v in unanswered_pertinent_negatives(state, vocabulary).values())
        unanswered += missing
        studies += missing > 0
        asked += sum(
            len(vocabulary.question_set(region).yes_no_concepts)
            for region, r in state.regions.items()
            if region in regions and r.status is RegionStatus.ASSESSED
        )
    return Rate.of(unanswered, asked), Rate.of(studies, len(states))


# -- failures and conflicts ---------------------------------------------------------------


def _code_count(per_study: list[list[object]]) -> CodeCount:
    n = len(per_study)
    total = sum(len(items) for items in per_study)
    return CodeCount(
        total=total,
        per_study=total / n if n else None,
        studies=Rate.of(sum(bool(items) for items in per_study), n),
    )


def _cause(failure: FailureRecord, run: RunLog) -> str:
    """`FailureRecord.cause`, or for logs written before it existed, the failing node's type."""
    if failure.cause is not None:
        return failure.cause
    node_type = run.manifest.node_types.get(failure.node_id or "")
    return _CAUSE_BY_NODE_TYPE.get(node_type, UNKNOWN_CAUSE) if node_type else UNKNOWN_CAUSE


def _forced_template(states: list[State], run: RunLog) -> dict[str, CodeCount]:
    causes = [c.value for c in ForcedTemplateCause] + [UNKNOWN_CAUSE]
    per_study = [
        [_cause(f, run) for f in s.failures if f.code is FailureCode.FORCED_TEMPLATE]
        for s in states
    ]
    return {
        cause: _code_count([[c for c in study if c == cause] for study in per_study])
        for cause in causes
    }


def _node_key(failure: FailureRecord) -> str:
    return failure.node_id or STUDY_LEVEL


def _failures_by_node(states: list[State]) -> dict[str, dict[str, CodeCount]]:
    """Per node and failure code (only codes that occur there): occurrences, studies with
    at least one / studies. Failures with no node are keyed `STUDY_LEVEL`."""
    found = sorted({(_node_key(f), f.code.value) for s in states for f in s.failures})
    out: dict[str, dict[str, CodeCount]] = defaultdict(dict)
    for node, code in found:
        out[node][code] = _code_count(
            [
                [f for f in s.failures if (_node_key(f), f.code.value) == (node, code)]
                for s in states
            ]
        )
    return dict(out)


def _budget_floor_by_decision_node(
    states: list[State], decisions: list[DecisionRecord]
) -> dict[str, CodeCount]:
    """`budget_floor` per DECIDE node (one per refused DECIDE visit, §5.2, so the total
    over `decide_visits` is the per-visit rate), zeros included for every DECIDE node with
    a decision record."""
    return {
        node: _code_count([[f for f in _floors(s) if f.node_id == node] for s in states])
        for node in _decision_nodes(decisions)
    }


def _decision_nodes(decisions: list[DecisionRecord]) -> list[str]:
    """The DECIDE nodes of the group: every DECIDE visit logs a decision record."""
    return sorted({d.decision_node for d in decisions})


def _floors(state: State) -> list[FailureRecord]:
    return [f for f in state.failures if f.code is FailureCode.BUDGET_FLOOR]


def _budget_floor_by_trigger(
    states: list[State], decisions: list[DecisionRecord]
) -> dict[str, CodeCount]:
    """`budget_floor` per TRIGGERS edge, keyed "<triggering node> -> <refused target>":
    the records at nodes that are not DECIDE nodes, by `FailureRecord.targets` (one per
    refused trigger). Edges refused at least once only; records without targets (logs
    written before the field) are counted in `failures_by_node` only."""
    deciding = set(_decision_nodes(decisions))

    def edges(state: State) -> list[str]:
        return [
            f"{f.node_id} -> {target}"
            for f in _floors(state)
            if f.node_id not in deciding
            for target in f.targets
        ]

    per_study = [edges(s) for s in states]
    return {
        edge: _code_count([[e for e in study if e == edge] for study in per_study])
        for edge in sorted({e for study in per_study for e in study})
    }


def _decide_visits(states: list[State], decisions: list[DecisionRecord]) -> dict[str, int]:
    """DECIDE visits per decision node in the final attempts' paths, the attempts whose
    failures the state holds."""
    return {
        node: sum(step.node_id == node for s in states for step in s.path)
        for node in _decision_nodes(decisions)
    }


def _template_failures(state: State) -> list[FailureRecord]:
    return [f for f in state.failures if f.code is FailureCode.TEMPLATE_CHECK_FAILED]


def _template_check_failed(states: list[State]) -> Rate:
    """Studies with a failing template check / studies with a forced template (CC-1)."""
    forced = [s for s in states if any(f.code is FailureCode.FORCED_TEMPLATE for f in s.failures)]
    return Rate.of(sum(bool(_template_failures(s)) for s in forced), len(forced))


def _template_checks_by_name(states: list[State]) -> dict[str, int]:
    """`template_check_failed` records naming each check (`detail` lists the failing
    checks, comma-separated); every `FinalCheckResult` check, zeros included."""
    counts = dict.fromkeys(FinalCheckResult.model_fields, 0)
    for state in states:
        for failure in _template_failures(state):
            for name in filter(None, (n.strip() for n in failure.detail.split(","))):
                counts[name] = counts.get(name, 0) + 1
    return counts


def _side_inconsistent(state: State) -> set[str]:
    """Concepts with a (concept, OTHER text) whose findings include `bilateral` from one
    region and right or left from another (v0.7.1 CC-3). Findings are present_* and
    indeterminate entries without merge sources: the entries the writer writes."""
    sources = {i for e in state.evidence for i in e.derived_from}
    regions: dict[tuple[str, str | None], dict[Side, set[str]]] = defaultdict(
        lambda: defaultdict(set)
    )
    for e in state.evidence:
        if e.assertion in FINDING_ASSERTIONS and e.entry_id not in sources:
            regions[(e.concept, e.other_text)][e.side].add(e.region)
    return {
        concept
        for (concept, _), by_side in regions.items()
        if any(
            b != r
            for b in by_side[Side.BILATERAL]
            for r in by_side[Side.RIGHT] | by_side[Side.LEFT]
        )
    }


def _conflicts(
    states: list[State],
) -> tuple[dict[str, ConflictCount], dict[str, ConflictCount]]:
    """By type and status; advisory types (flags only) apart from those the verifier handles,
    so evolution's conflict statistics (§7.2) are not inflated."""
    totals: Counter[str] = Counter()
    statuses: dict[str, Counter[str]] = defaultdict(Counter)
    for state in states:
        for conflict in state.conflicts:
            totals[conflict.type] += 1
            statuses[conflict.type][conflict.status.value] += 1
    counts = {
        t: ConflictCount(total=totals[t], by_status=dict(sorted(statuses[t].items())))
        for t in sorted(totals)
    }
    advisory = {t: c for t, c in counts.items() if t in ADVISORY_CONFLICT_TYPES}
    handled = {t: c for t, c in counts.items() if t not in ADVISORY_CONFLICT_TYPES}
    return advisory, handled


# -- advice, cost, report ------------------------------------------------------------------


def _adherence(decisions: Iterable[DecisionRecord]) -> Rate:
    """Decisions that followed the suggestion / decisions with a suggested action (0007)."""
    with_suggestion = [d for d in decisions if d.adherence is not None]
    return Rate.of(sum(bool(d.adherence) for d in with_suggestion), len(with_suggestion))


def _discarded(decisions: Iterable[DecisionRecord]) -> Rate:
    """Discarded advice / decisions where advice was generated (more than `proceed`)."""
    advised = [d for d in decisions if d.guidance_input_hash is not None]
    return Rate.of(sum(d.discarded for d in advised), len(advised))


def _guided(decision: DecisionRecord) -> bool:
    """The DECIDE visit made a guidance call: more than `proceed` was admissible (0007)."""
    return decision.guidance_input_hash is not None


def _guidance_call_rate(decisions: list[DecisionRecord]) -> Rate:
    """Decisions with a guidance call / decisions (DECIDE visits, every attempt)."""
    return Rate.of(sum(_guided(d) for d in decisions), len(decisions))


def _per_node(calls: list[CallRecord], n_studies: int) -> dict[str, NodeCost]:
    by_node: dict[str, list[CallRecord]] = defaultdict(list)
    for call in calls:
        by_node[call.node_id].append(call)
    return {
        node_id: NodeCost(
            calls=len(node_calls),
            tokens_in=sum(c.tokens_in for c in node_calls),
            tokens_out=sum(c.tokens_out for c in node_calls),
            latency_s=sum(c.latency_s for c in node_calls),
            calls_per_study=len(node_calls) / n_studies if n_studies else None,
        )
        for node_id, node_calls in sorted(by_node.items())
    }


def _study_normal(states: list[State]) -> dict[str, int]:
    counts = Counter(
        s.derived.study_normal.value if s.derived.study_normal else "missing" for s in states
    )
    return {key: counts[key] for key in [*(v.value for v in StudyNormal), "missing"]}


# -- Markdown ------------------------------------------------------------------------------


def render_markdown(summary: MeasureSummary) -> str:
    lines = [f"# Process measures: run {summary.run_id}", ""]
    if summary.smoke_test:
        lines += [
            "**SMOKE TEST (split SMOKE)**: a smoke test of the models with placeholder "
            "templates, measured on request. Nothing here is a result.",
            "",
        ]
    if summary.backend_kind is BackendKind.SCRIPTED:
        lines += [
            "**SIMULATED (scripted backends)**: model outputs in this run are scripted. "
            "The measures show the procedure and logging, not results.",
            "",
        ]
    kind = "not recorded" if summary.backend_kind is None else summary.backend_kind.value
    lines += [f"Backends: {kind}", ""]
    if not summary.vocabulary_checked:
        lines += ["Unanswered pertinent negatives: not computed (no vocabulary given).", ""]
    for problem in summary.problems:
        lines += [f"- log problem: {problem.file}:{problem.line}: {problem.message}"]
    if summary.problems:
        lines.append("")
    if not summary.groups:
        lines += ["No studies.", ""]
    for g in summary.groups:
        key = g.key
        lines += [
            f"## {key.run_id} / {key.arm.value} / {key.graph_id} ({g.n_studies} studies)",
            "",
            "| measure | value | detail |",
            "|---|---|---|",
        ]
        lines += _rows(g)
        lines.append("")
    return "\n".join(lines)


def _rate_row(name: str, rate: Rate | None) -> str:
    if rate is None:
        return f"| {name} | not computed | |"
    value = "n/a" if rate.value is None else f"{rate.value:.3f}"
    return f"| {name} | {value} | {rate.numerator}/{rate.denominator} |"


def _stats_row(name: str, stats: Stats) -> str:
    if stats.n == 0:
        return f"| {name} | n/a | n=0 |"
    return (
        f"| {name} | {stats.mean:.2f} | median {stats.median:.2f}, max {stats.max:g}, n={stats.n} |"
    )


def _count_row(name: str, count: CodeCount) -> str:
    return (
        f"| {name} | {count.total} | studies {count.studies.numerator}/"
        f"{count.studies.denominator} |"
    )


def _rows(g: GroupMeasures) -> list[str]:
    rows = [
        _rate_row("region coverage", g.region_coverage),
        *(_rate_row(f"not_assessed: {r}", rate) for r, rate in g.not_assessed_by_region.items()),
        _rate_row("limitation-sentence rate", g.limitation_sentence_rate),
        _stats_row("limitation sentences per study", g.limitation_sentences_per_study),
        _rate_row("traceability (structural)", g.traceability_structural),
        _rate_row("traceability (verified)", g.traceability_verified),
        _rate_row("OTHER rate", g.other_rate),
        _rate_row("studies with OTHER", g.studies_with_other),
        _rate_row("OTHER naming an active concept", g.other_naming_active),
        _rate_row(
            "studies with OTHER naming an active concept", g.studies_with_other_naming_active
        ),
        *(
            _count_row(f"OTHER naming an active concept: {region}", c)
            for region, c in g.other_naming_active_by_region.items()
        ),
        _rate_row("unanswered pertinent negatives", g.unanswered_pertinent_negatives),
        _rate_row("studies with unanswered negatives", g.studies_with_unanswered),
        *(_count_row(f"failure: {code}", c) for code, c in g.failures_by_code.items()),
        *(
            _count_row(f"failures at {node}: {code}", c)
            for node, codes in g.failures_by_node.items()
            for code, c in codes.items()
        ),
        *(
            _count_row(f"budget_floor at {node}", c)
            for node, c in g.budget_floor_by_decision_node.items()
        ),
        *(f"| DECIDE visits: {node} | {n} | |" for node, n in g.decide_visits.items()),
        *(
            _count_row(f"budget_floor at {edge}", c)
            for edge, c in g.budget_floor_by_trigger.items()
        ),
        *(
            _count_row(f"forced_template: {cause}", c)
            for cause, c in g.forced_template_by_cause.items()
        ),
        _rate_row(
            "template_check_failed (studies with a forced template)", g.template_check_failed
        ),
        *(
            f"| template_check_failed: {name} | {n} | |"
            for name, n in g.template_check_failed_by_check.items()
        ),
        _count_row("certainty_mismatch", g.certainty_mismatch),
        _rate_row("cross-region side inconsistency", g.side_inconsistency),
        *(
            _rate_row(f"side inconsistency: {concept}", r)
            for concept, r in g.side_inconsistency_by_concept.items()
        ),
        *(
            f"| advisory conflict: {t} | {c.total} | {c.by_status} |"
            for t, c in g.conflicts_advisory.items()
        ),
        *(
            f"| handled conflict: {t} | {c.total} | {c.by_status} |"
            for t, c in g.conflicts_handled.items()
        ),
        _rate_row("advice adherence", g.advice_adherence),
        _rate_row("discarded advice", g.discarded_advice),
        _rate_row("guidance-call rate", g.guidance_call_rate),
        _stats_row("guidance calls per study", g.guidance_calls_per_study),
        _stats_row("calls per study", g.calls_per_study),
        _stats_row("tokens in per study", g.tokens_in_per_study),
        _stats_row("tokens out per study", g.tokens_out_per_study),
        _stats_row("latency (s) per study", g.latency_s_per_study),
        _stats_row("GPU-seconds per study", g.gpu_seconds_per_study),
        _stats_row("wall-clock (s) per study", g.wall_clock_s_per_study),
        *(
            f"| node {node}: calls | {c.calls} | tokens {c.tokens_in}/{c.tokens_out}, "
            f"latency {c.latency_s:g} s |"
            for node, c in g.per_node.items()
        ),
        _stats_row("report words", g.report_words),
        _stats_row("report sentences", g.report_sentences),
        f"| study_normal | {g.study_normal} | |",
    ]
    return rows
