"""Splits by patient, seeded and stratified (spec v0.7 §8.4, as adapted to MIMIC-CXR; decision
0014).

- TEST comes from the official test split only: an ordered list of one study per patient, in
  which every prefix keeps the strata's shares, so that TEST n (set after P0) is its first n.
- PILOT, CONFIRM and POOL come from train + validate. PILOT and CONFIRM hold one study per
  patient, allocated proportionally to the strata of the patients' chosen studies; POOL is the
  remaining patients with all their studies.

Every seeded choice orders by a SHA-256 of (seed, purpose, ID), so the result depends only on
the seed and the IDs: not on the input order, nor on the Python version's random generator, nor
on the study-hash key.
"""

import hashlib
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from chestxpg.data.errors import DataFileError, DataIntegrityError
from chestxpg.data.strata import Stratum

# Spec v0.7 §8.4: provisional sizes.
PILOT_SIZE = 150
CONFIRM_SIZE = 200
OFFICIAL_TEST = "test"


@dataclass(frozen=True)
class Study:
    subject_id: str
    study_id: str
    dicom_id: str
    official_split: str
    stratum: Stratum


@dataclass(frozen=True)
class Splits:
    pilot: tuple[Study, ...]
    confirm: tuple[Study, ...]
    test: tuple[Study, ...]  # in list order
    pool: tuple[Study, ...]
    extra_test: int  # studies dropped because their patient has another study in TEST
    extra_pilot_confirm: int  # likewise for PILOT and CONFIRM


def _rank(seed: int, purpose: str) -> Callable[[str], str]:
    def key(value: str) -> str:
        return hashlib.sha256(f"{seed}|{purpose}|{value}".encode()).hexdigest()

    return key


def _one_per_patient(studies: Iterable[Study], seed: int) -> dict[str, Study]:
    """Patient -> the study chosen for them."""
    # DRAFT(spec§8.4): one study per patient in PILOT, CONFIRM and TEST, a seeded choice among
    # the patient's eligible studies.
    rank = _rank(seed, "one-study-per-patient")
    chosen: dict[str, Study] = {}
    for study in studies:
        current = chosen.get(study.subject_id)
        if current is None or rank(study.study_id) < rank(current.study_id):
            chosen[study.subject_id] = study
    return chosen


def _allocate(total: int, counts: Mapping[Stratum, int]) -> dict[Stratum, int]:
    """`total` split in proportion to `counts` by largest remainder (ties in `Stratum` order)."""
    population = sum(counts.values())
    if population == 0:
        return dict.fromkeys(Stratum, 0)
    shares = {s: total * counts[s] // population for s in Stratum}
    remainders = {s: total * counts[s] % population for s in Stratum}
    for stratum in sorted(Stratum, key=lambda s: -remainders[s])[: total - sum(shares.values())]:
        shares[stratum] += 1
    return shares


def _proportional_order(studies: Sequence[Study], seed: int) -> tuple[Study, ...]:
    """A seeded order in which every prefix is within one study of each stratum's share: each
    next study comes from the stratum furthest behind its share."""
    rank = _rank(seed, "test-order")
    by_stratum: dict[Stratum, list[Study]] = {s: [] for s in Stratum}
    for study in sorted(studies, key=lambda s: rank(s.study_id)):
        by_stratum[study.stratum].append(study)
    taken = dict.fromkeys(Stratum, 0)
    ordered: list[Study] = []
    for _ in studies:
        next_stratum = min(
            (s for s in Stratum if taken[s] < len(by_stratum[s])),
            key=lambda s: Fraction(taken[s] + 1, len(by_stratum[s])),
        )
        ordered.append(by_stratum[next_stratum][taken[next_stratum]])
        taken[next_stratum] += 1
    return tuple(ordered)


def _manifest_order(studies: Iterable[Study], seed: int) -> tuple[Study, ...]:
    rank = _rank(seed, "manifest-order")
    return tuple(sorted(studies, key=lambda s: rank(s.study_id)))


def assign_splits(
    studies: Sequence[Study], seed: int, pilot_size: int, confirm_size: int
) -> Splits:
    """The four splits of the eligible `studies`. Raises `DataFileError` if no official test
    study is eligible, or if too few patients are left for PILOT and CONFIRM (the sizes are
    never reduced)."""
    test_side = [s for s in studies if s.official_split == OFFICIAL_TEST]
    dev_side = [s for s in studies if s.official_split != OFFICIAL_TEST]
    if not test_side:
        raise DataFileError("no eligible study in the official test split")
    test_chosen = _one_per_patient(test_side, seed)

    chosen = _one_per_patient(dev_side, seed)
    if pilot_size + confirm_size > len(chosen):
        raise DataFileError(
            f"PILOT {pilot_size} + CONFIRM {confirm_size} needs more patients than the "
            f"{len(chosen)} eligible in train and validate"
        )
    rank = _rank(seed, "pilot-confirm")
    by_stratum: dict[Stratum, list[Study]] = {s: [] for s in Stratum}
    for subject in sorted(chosen, key=rank):
        by_stratum[chosen[subject].stratum].append(chosen[subject])
    counts = {s: len(by_stratum[s]) for s in Stratum}
    # Cumulative, so that a stratum is never over-drawn and PILOT does not depend on CONFIRM.
    pilot_shares = _allocate(pilot_size, counts)
    both_shares = _allocate(pilot_size + confirm_size, counts)
    pilot: list[Study] = []
    confirm: list[Study] = []
    for stratum in Stratum:
        pilot += by_stratum[stratum][: pilot_shares[stratum]]
        confirm += by_stratum[stratum][pilot_shares[stratum] : both_shares[stratum]]

    held = {s.subject_id for s in (*pilot, *confirm)}
    pool = [s for s in dev_side if s.subject_id not in held]
    return Splits(
        pilot=_manifest_order(pilot, seed),
        confirm=_manifest_order(confirm, seed),
        test=_proportional_order(list(test_chosen.values()), seed),
        pool=_manifest_order(pool, seed),
        extra_test=len(test_side) - len(test_chosen),
        extra_pilot_confirm=len(dev_side) - len(pool) - len(held),
    )


def check_splits(splits: Splits) -> None:
    """Raise `DataIntegrityError` unless: TEST holds only official test studies and the others
    none; no subject is in more than one split; PILOT, CONFIRM and TEST hold one study per
    patient."""
    groups = {
        "PILOT": splits.pilot,
        "CONFIRM": splits.confirm,
        "TEST": splits.test,
        "POOL": splits.pool,
    }
    for name, group in groups.items():
        for study in group:
            if (study.official_split == OFFICIAL_TEST) != (name == "TEST"):
                raise DataIntegrityError(f"{name} holds a study of the wrong official split")
    owners: dict[str, set[str]] = defaultdict(set)
    for name, group in groups.items():
        for study in group:
            owners[study.subject_id].add(name)
    if any(len(names) > 1 for names in owners.values()):
        raise DataIntegrityError("a subject is in more than one split")
    for name in ("PILOT", "CONFIRM", "TEST"):
        subjects = [study.subject_id for study in groups[name]]
        if len(subjects) != len(set(subjects)):
            raise DataIntegrityError(f"{name} breaks one study per patient")
