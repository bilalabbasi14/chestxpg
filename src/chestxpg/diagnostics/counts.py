"""The judging counts of a template round on PILOT (task 3d; researcher decisions 2026-11-23,
O2 and O3), from a graph run's logs, without evaluators:

- per study (by study hash), the concepts its final evidence holds present (`present_*`) and
  those it holds only indeterminate; OTHER is left out;
- per region-read node, its parsed reads and those where at least `copy_at` findings share one
  assertion ("list copying");
- per region, the studies that end with it `not_assessed`;
- per concept, the findings items answered `not_seen` (the checklist value), and the reads that
  answer it both `not_seen` and with an assertion ("conflicts": the parser keeps the
  assertion; task 3d iteration 2);
- guidance: decisions with a guidance call, those whose advice was discarded, those whose
  advice ends with a suggested-action line, and the `invalid_choice` failures.

The reference labels are joined by the caller (`scripts/pilot_counts.py`), which reads the
manifest and the label file through the data module; this module never reads data files. The
study hashes it returns stay with the caller: nothing here prints.
"""

from collections import Counter
from dataclasses import dataclass, field

from chestxpg.enums import Assertion, FailureCode, Outcome, RegionStatus
from chestxpg.executor.runners import recorded_placeholders, replay_region_reply
from chestxpg.state.models import OTHER_CONCEPT_ID
from chestxpg.tracing import RunLog
from chestxpg.vocab import Vocabulary

PRESENT = frozenset({Assertion.PRESENT_DEFINITE, Assertion.PRESENT_PROBABLE})
SUGGESTION_PREFIX = "suggested action:"  # the guidance reply's last line (spec §4.3)


@dataclass(frozen=True)
class StudyConcepts:
    present: frozenset[str]
    indeterminate: frozenset[str]  # indeterminate and not present


@dataclass
class ReadCopying:
    reads: int = 0
    copied: int = 0


@dataclass
class GuidanceCounts:
    calls: int = 0
    discarded: int = 0
    suggestion_line: int = 0
    invalid_choice: int = 0


@dataclass
class RoundCounts:
    run_id: str
    studies: dict[str, StudyConcepts] = field(default_factory=dict)  # by study hash
    list_copying: dict[str, ReadCopying] = field(default_factory=dict)  # by node ID
    not_assessed: dict[str, int] = field(default_factory=dict)  # by region
    not_seen: dict[str, int] = field(default_factory=dict)  # by concept
    not_seen_conflicts: dict[str, int] = field(default_factory=dict)  # reads, by concept
    guidance: GuidanceCounts = field(default_factory=GuidanceCounts)


def round_counts(run: RunLog, vocabulary: Vocabulary, *, copy_at: int) -> RoundCounts:
    """The counts of one graph run. Raises `ValueError` for a `copy_at` below 2."""
    if copy_at < 2:
        raise ValueError("copy_at must be at least 2: one finding cannot repeat an assertion")
    counts = RoundCounts(run_id=run.manifest.run_id)
    not_assessed: Counter[str] = Counter({region: 0 for region in vocabulary.region_ids()})
    for study in run.studies:
        state = study.final_state
        entries = [e for e in state.evidence if e.concept != OTHER_CONCEPT_ID]
        present = frozenset(e.concept for e in entries if e.assertion in PRESENT)
        hedged = (
            frozenset(e.concept for e in entries if e.assertion is Assertion.INDETERMINATE)
            - present
        )
        counts.studies[study.study_hash] = StudyConcepts(present=present, indeterminate=hedged)
        for region, region_state in state.regions.items():
            if region_state.status is RegionStatus.NOT_ASSESSED and region in not_assessed:
                not_assessed[region] += 1
        counts.guidance.invalid_choice += sum(
            f.code is FailureCode.INVALID_CHOICE for f in state.failures
        )
    counts.not_assessed = dict(not_assessed)

    not_seen: Counter[str] = Counter()
    conflicts: Counter[str] = Counter()
    placeholders = recorded_placeholders(run.manifest.config)
    for call in run.calls:
        if call.status is not Outcome.OK:
            continue
        replay = replay_region_reply(
            vocabulary,
            call.template_id,
            call.raw_output,
            call.parsed_output,
            call.status,
            other_placeholders=placeholders,
        )
        if replay is None:
            continue
        reads = counts.list_copying.setdefault(call.node_id, ReadCopying())
        reads.reads += 1
        assertions = Counter(
            a.assertion
            for a in replay.answers
            if not a.from_yes_no and a.concept != OTHER_CONCEPT_ID
        )
        if assertions and max(assertions.values()) >= copy_at:
            reads.copied += 1
        not_seen.update(concept for _, concept in replay.not_seen)
        seen = {(a.region, a.concept) for a in replay.answers if not a.from_yes_no}
        conflicts.update({concept for _, concept in set(replay.not_seen) & seen})
    counts.not_seen = dict(not_seen)
    counts.not_seen_conflicts = dict(conflicts)

    for decision in run.decisions:
        if decision.guidance_input_hash is None:
            continue
        counts.guidance.calls += 1
        counts.guidance.discarded += decision.discarded
        lines = [line.strip() for line in decision.advice_text.splitlines() if line.strip()]
        if lines and lines[-1].lower().startswith(SUGGESTION_PREFIX):
            counts.guidance.suggestion_line += 1
    return counts
