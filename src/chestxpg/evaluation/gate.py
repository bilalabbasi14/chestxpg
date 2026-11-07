"""Gate evaluator scoring (spec v0.7 §7.5; D5-D8; decision 0015).

Per study and per gate label: a label is asserted when the labeler's value is in the rule's
asserted set (primary rule: positive or uncertain; sensitivity rule: positive). A false finding
is a label the generated text asserts and the reference does not; a missed finding is the
reverse; errors are their sum. Labels outside the gate set never count. With families
collapsed (D8), each label family counts as one label, asserted if any member is.

The gate's acceptance decision (bootstrap bound, margin m, tolerances, ties rejected) is not
here: it needs m and tau_c, which P2 sets (spec §20 #11).
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

from chestxpg.evaluation.errors import EvaluationError
from chestxpg.evaluation.labels import GATE_RULE, LabelTables, LabelValue


class GateErrorKind(StrEnum):
    FALSE_FINDING = "false_finding"  # generated asserted, reference not
    MISSED_FINDING = "missed_finding"  # reference asserted, generated not


class GateMeasure(StrEnum):
    """What a paired vector compares: the gate's errors, or one guard category (§7.5 #2)."""

    ERRORS = "errors"
    FALSE_FINDINGS = "false_findings"
    MISSED_FINDINGS = "missed_findings"


class _GateModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LabelOutcome(_GateModel):
    """One gate label (or collapsed family) of one study."""

    label: str
    generated_asserted: bool
    reference_asserted: bool
    error: GateErrorKind | None
    concepts: tuple[str, ...]  # the inverse map's concepts, for attribution (spec §7.2)


class GateScore(_GateModel):
    """One study's gate score under one rule, with or without the families collapsed."""

    rule: str
    families_collapsed: bool
    outcomes: tuple[LabelOutcome, ...]  # gate labels in file order; a family at its first member

    @property
    def false_findings(self) -> int:
        return sum(o.error is GateErrorKind.FALSE_FINDING for o in self.outcomes)

    @property
    def missed_findings(self) -> int:
        return sum(o.error is GateErrorKind.MISSED_FINDING for o in self.outcomes)

    @property
    def errors(self) -> int:
        return self.false_findings + self.missed_findings

    def measure(self, measure: GateMeasure) -> int:
        value: int = getattr(self, measure.value)
        return value


def score_gate(
    generated: Mapping[str, Any],
    reference: Mapping[str, Any],
    tables: LabelTables,
    *,
    rule: str = GATE_RULE,
    collapse_families: bool = False,
) -> GateScore:
    """Score one study from the labeler's outputs on its generated and reference texts.

    Each output must hold exactly the labeler's labels: a missing label is an error, never a
    blank. Raises `EvaluationError` for an incomplete output or an unknown rule.
    """
    if rule not in tables.rules:
        raise EvaluationError(
            f"unknown assertion rule {rule!r}; the vocabulary has {list(tables.rules)}"
        )
    asserting = tables.rules[rule]
    gen = tables.check_labels(generated)
    ref = tables.check_labels(reference)
    outcomes = []
    for name, members in _groups(tables, collapse_families):
        gen_asserted = _asserted(gen, members, asserting)
        ref_asserted = _asserted(ref, members, asserting)
        if gen_asserted and not ref_asserted:
            error: GateErrorKind | None = GateErrorKind.FALSE_FINDING
        elif ref_asserted and not gen_asserted:
            error = GateErrorKind.MISSED_FINDING
        else:
            error = None
        concepts = dict.fromkeys(c for m in members for c in tables.inverse_map.get(m, ()))
        outcomes.append(
            LabelOutcome(
                label=name,
                generated_asserted=gen_asserted,
                reference_asserted=ref_asserted,
                error=error,
                concepts=tuple(concepts),
            )
        )
    return GateScore(rule=rule, families_collapsed=collapse_families, outcomes=tuple(outcomes))


def _asserted(
    labels: Mapping[str, LabelValue], members: tuple[str, ...], asserting: frozenset[LabelValue]
) -> bool:
    return any(labels[m] in asserting for m in members)


def _groups(tables: LabelTables, collapse: bool) -> list[tuple[str, tuple[str, ...]]]:
    """(name, member labels) per scored label: each gate label alone, or with `collapse` each
    family as one, at the place of its first member."""
    if not collapse:
        return [(label, (label,)) for label in tables.gate_labels]
    family_of = {m: name for name, members in tables.families.items() for m in members}
    groups: list[tuple[str, tuple[str, ...]]] = []
    placed: set[str] = set()
    for label in tables.gate_labels:
        family = family_of.get(label)
        if family is None:
            groups.append((label, (label,)))
        elif family not in placed:
            placed.add(family)
            groups.append((family, tables.families[family]))
    return groups


class PairedVector(_GateModel):
    """Per-study values of a candidate and the incumbent on the same studies, in study-hash
    order: d_i = candidate_i - incumbent_i (spec §7.5)."""

    measure: GateMeasure
    study_hashes: tuple[str, ...]
    candidate: tuple[int, ...]
    incumbent: tuple[int, ...]

    @property
    def differences(self) -> tuple[int, ...]:
        return tuple(c - i for c, i in zip(self.candidate, self.incumbent, strict=True))


def paired_vector(
    candidate: Mapping[str, GateScore],
    incumbent: Mapping[str, GateScore],
    *,
    measure: GateMeasure = GateMeasure.ERRORS,
) -> PairedVector:
    """Pair two graphs' gate scores by study hash. Both must cover the same studies, under one
    rule and one family setting. The order is the sorted study hashes, so that it depends on
    neither input's order. Raises `EvaluationError` otherwise."""
    if not candidate and not incumbent:
        raise EvaluationError("no studies to pair")
    only_candidate = candidate.keys() - incumbent.keys()
    only_incumbent = incumbent.keys() - candidate.keys()
    if only_candidate or only_incumbent:
        raise EvaluationError(
            f"the two sides cover different studies: {len(only_candidate)} only in the "
            f"candidate, {len(only_incumbent)} only in the incumbent"
        )
    scores = [*candidate.values(), *incumbent.values()]
    if len({s.rule for s in scores}) > 1:
        raise EvaluationError("the scores use different assertion rules")
    if len({s.families_collapsed for s in scores}) > 1:
        raise EvaluationError("the scores differ in whether label families are collapsed")
    order = tuple(sorted(candidate))
    return PairedVector(
        measure=measure,
        study_hashes=order,
        candidate=tuple(candidate[s].measure(measure) for s in order),
        incumbent=tuple(incumbent[s].measure(measure) for s in order),
    )
