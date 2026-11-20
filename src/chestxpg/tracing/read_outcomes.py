"""What a run's region reads and zooms answered (decision 0020), for comparing prompt variants.

Read from the call log's parsed replies, before the verifier or any later step changes
anything, so a count shows what the prompts drew from the model:

- per concept, each study counts once: present (definite or probable) if any of its region
  reads asserts or answers the concept present, else indeterminate if any says so, else
  absent if any answers it absent, else not read. Findings and yes/no answers count alike;
  only the concept's exact ID counts (the item parser maps or drops any other name, and
  this count does not guess);
- per zoom call, its assertion, or `unparsed` when no assertion could be read (a parse
  failure or a failed call).

Next to it, `kept` counts each study's final evidence the same way (decision 0020 amendment
2026-11-20): per concept, the strongest assertion of its entries, else none (`not_read`). The
two differ where the item parser dropped or changed an item, or the verifier changed an
entry.

A region read is a call that ended OK at a node the manifest types ASSESS_REGION; a zoom, at
a ZOOM node. Arm A has neither.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from chestxpg.enums import Assertion, Outcome
from chestxpg.graph import NodeType
from chestxpg.tracing.reader import RunLog

PRESENT = frozenset({Assertion.PRESENT_DEFINITE.value, Assertion.PRESENT_PROBABLE.value})
UNPARSED = "unparsed"
_RANK = {
    Assertion.PRESENT_DEFINITE.value: 3,
    Assertion.PRESENT_PROBABLE.value: 3,
    Assertion.INDETERMINATE.value: 2,
    Assertion.ABSENT.value: 1,
}
ZOOM_ANSWERS = (
    Assertion.PRESENT_DEFINITE.value,
    Assertion.PRESENT_PROBABLE.value,
    Assertion.INDETERMINATE.value,
    Assertion.ABSENT.value,
)


@dataclass(frozen=True)
class ConceptOutcomes:
    """Studies per outcome for one concept; the four add up to the run's studies."""

    present: int
    indeterminate: int
    absent: int
    not_read: int  # for `kept`: no entry of the concept


@dataclass(frozen=True)
class ReadOutcomes:
    studies: int
    calls: int  # every call of the run, region reads or not
    concepts: dict[str, ConceptOutcomes]  # what the region reads' replies said
    zooms: dict[str, int]  # each zoom call's assertion, or UNPARSED
    kept: dict[str, ConceptOutcomes]  # what the studies' final evidence kept

    @property
    def calls_per_study(self) -> float | None:
        return self.calls / self.studies if self.studies else None


def _said(reply: Mapping[str, Any]) -> Iterable[tuple[str, str]]:
    """(concept, assertion) for each finding and yes/no answer of a region read's reply."""
    for part, value in (("findings", "assertion"), ("yes_no", "answer")):
        items = reply.get(part)
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict):
                concept, said = item.get("concept"), item.get(value)
                if isinstance(concept, str) and isinstance(said, str) and said in _RANK:
                    yield concept, said


def read_outcomes(run: RunLog, concepts: Iterable[str]) -> ReadOutcomes:
    """`concepts`, in their order: per concept, the studies by their region reads' strongest
    answer; and each zoom call's answer."""
    wanted = list(dict.fromkeys(concepts))
    node_types = run.manifest.node_types
    studies = {s.study_hash for s in run.studies} | {c.study_hash for c in run.calls}
    strongest: dict[str, dict[str, int]] = defaultdict(dict)  # concept -> study -> rank
    zooms = dict.fromkeys([*ZOOM_ANSWERS, UNPARSED], 0)
    for call in run.calls:
        node_type = node_types.get(call.node_id)
        reply = call.parsed_output if call.status is Outcome.OK else None
        if node_type is NodeType.ZOOM:
            said = reply.get("assertion") if isinstance(reply, dict) else None
            zooms[said if said in ZOOM_ANSWERS else UNPARSED] += 1
        elif node_type is NodeType.ASSESS_REGION and isinstance(reply, dict):
            for concept, answer in _said(reply):
                by_study = strongest[concept]
                by_study[call.study_hash] = max(by_study.get(call.study_hash, 0), _RANK[answer])
    kept: dict[str, dict[str, int]] = defaultdict(dict)
    for study in run.studies:
        for entry in study.final_state.evidence:
            by_study = kept[entry.concept]
            rank = _RANK[entry.assertion.value]
            by_study[study.study_hash] = max(by_study.get(study.study_hash, 0), rank)
    return ReadOutcomes(
        studies=len(studies),
        calls=len(run.calls),
        concepts=_counted(wanted, strongest, len(studies)),
        zooms=zooms,
        kept=_counted(wanted, kept, len(studies)),
    )


def _counted(
    concepts: list[str], strongest: Mapping[str, Mapping[str, int]], studies: int
) -> dict[str, ConceptOutcomes]:
    outcomes = {}
    for concept in concepts:
        ranks = list(strongest.get(concept, {}).values())
        present, indeterminate, absent = (ranks.count(r) for r in (3, 2, 1))
        outcomes[concept] = ConceptOutcomes(
            present=present,
            indeterminate=indeterminate,
            absent=absent,
            not_read=studies - len(ranks),
        )
    return outcomes
