"""Splits by patient, seeded and stratified (spec v0.7 §8.4 as adapted to MIMIC-CXR; decision
0014). Studies are generated; no value comes from the dataset."""

import random
from collections import Counter

import pytest

splits = pytest.importorskip("chestxpg.data.splits")
strata = pytest.importorskip("chestxpg.data.strata")
errors = pytest.importorskip("chestxpg.data.errors")
Study = splits.Study
Stratum = strata.Stratum
assign_splits = splits.assign_splits

pytestmark = pytest.mark.integrity

SEED = 20261104


def _cohort(dev: int = 80, test: int = 40, abnormal_every: int = 4) -> "list[Study]":
    """Patients with one to three studies; every `abnormal_every`-th study is abnormal."""
    studies: list[Study] = []
    study = 70000000
    for patient in range(dev + test):
        official = "test" if patient >= dev else ("validate" if patient % 5 == 0 else "train")
        for _ in range(1 + patient % 3):
            study += 1
            studies.append(
                Study(
                    subject_id=str(90000000 + patient),
                    study_id=str(study),
                    dicom_id=f"d{study}",
                    official_split=official,
                    stratum=Stratum.ABNORMAL if study % abnormal_every == 0 else Stratum.NORMAL,
                )
            )
    return studies


def _assign(studies: "list[Study] | None" = None, seed: int = SEED) -> "splits.Splits":
    return assign_splits(_cohort() if studies is None else studies, seed, 10, 20)


def _first_studies(cohort: "list[Study]") -> "list[Study]":
    """One study per patient, so a stratum's share of patients is known exactly."""
    first: dict[str, Study] = {}
    for study in cohort:
        first.setdefault(study.subject_id, study)
    return list(first.values())


def _abnormal(group: "tuple[Study, ...]") -> int:
    return sum(s.stratum is Stratum.ABNORMAL for s in group)


# ---------------------------------------------------------------------------
# patient disjointness, sizes, source of TEST
# ---------------------------------------------------------------------------


def test_no_subject_is_in_more_than_one_split() -> None:
    result = _assign()
    groups = [
        {s.subject_id for s in group}
        for group in (result.pilot, result.confirm, result.test, result.pool)
    ]

    for i, first in enumerate(groups):
        for second in groups[i + 1 :]:
            assert not first & second


def test_pilot_and_confirm_have_the_requested_sizes() -> None:
    result = _assign()

    assert (len(result.pilot), len(result.confirm)) == (10, 20)


def test_default_sizes_are_the_spec_values() -> None:
    assert (splits.PILOT_SIZE, splits.CONFIRM_SIZE) == (150, 200)


def test_default_sizes_on_a_cohort_large_enough() -> None:
    result = assign_splits(_cohort(dev=600, test=50), SEED, splits.PILOT_SIZE, splits.CONFIRM_SIZE)

    assert (len(result.pilot), len(result.confirm)) == (150, 200)
    assert len(result.pool) > 0


def test_test_is_drawn_only_from_the_official_test_split() -> None:
    result = _assign()

    assert result.test
    assert {s.official_split for s in result.test} == {"test"}


def test_pilot_confirm_and_pool_never_come_from_the_official_test_split() -> None:
    result = _assign()

    for group in (result.pilot, result.confirm, result.pool):
        assert "test" not in {s.official_split for s in group}


def test_test_lists_every_eligible_test_patient() -> None:
    cohort = _cohort()
    result = _assign(cohort)

    assert {s.subject_id for s in result.test} == {
        s.subject_id for s in cohort if s.official_split == "test"
    }


# ---------------------------------------------------------------------------
# one study per patient
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("group", ["pilot", "confirm", "test"])
def test_one_study_per_patient(group: str) -> None:
    subjects = [s.subject_id for s in getattr(_assign(), group)]

    assert len(subjects) == len(set(subjects))


def test_pool_keeps_every_study_of_its_patients() -> None:
    cohort = _cohort()
    result = _assign(cohort)
    pool_subjects = {s.subject_id for s in result.pool}

    assert set(result.pool) == {s for s in cohort if s.subject_id in pool_subjects}
    assert max(Counter(s.subject_id for s in result.pool).values()) > 1


def test_the_extra_studies_are_counted() -> None:
    cohort = _cohort()
    result = _assign(cohort)
    kept = len(result.pilot) + len(result.confirm) + len(result.test) + len(result.pool)

    assert result.extra_test > 0 and result.extra_pilot_confirm > 0
    assert kept + result.extra_test + result.extra_pilot_confirm == len(cohort)


# ---------------------------------------------------------------------------
# stratification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("group", ["pilot", "confirm"])
def test_pilot_and_confirm_are_proportional_to_the_patients(group: str) -> None:
    """Allocation by largest remainder over the patients' chosen studies: within one study of
    the exact share."""
    cohort = _first_studies(_cohort(dev=200, test=20))
    dev = [s for s in cohort if s.official_split != "test"]
    share = sum(s.stratum is Stratum.ABNORMAL for s in dev) / len(dev)
    chosen = getattr(assign_splits(cohort, SEED, 50, 80), group)

    assert 0 < _abnormal(chosen) < len(chosen)
    assert abs(_abnormal(chosen) - len(chosen) * share) <= 1


def test_every_prefix_of_the_test_list_keeps_the_stratum_share() -> None:
    """TEST n is set after P0 as the first n of the list, so any prefix must be stratified."""
    result = assign_splits(_cohort(dev=30, test=200, abnormal_every=3), SEED, 5, 5)
    share = _abnormal(result.test) / len(result.test)

    assert 0 < share < 1
    for n in range(1, len(result.test) + 1):
        assert abs(_abnormal(result.test[:n]) - n * share) <= 1, n


def test_an_empty_stratum_still_gives_the_requested_sizes() -> None:
    cohort = _cohort(dev=30, test=5, abnormal_every=10**9)  # no abnormal study at all

    result = assign_splits(cohort, SEED, 5, 5)
    assert _abnormal(result.pilot) == 0
    assert (len(result.pilot), len(result.confirm)) == (5, 5)


def test_a_rare_stratum_is_not_over_drawn_when_the_sizes_use_every_patient() -> None:
    """Pilot and pilot + confirm are allocated cumulatively, so the two never ask for more of a
    stratum than there is, however the rounding falls."""
    cohort = _first_studies(_cohort(dev=20, test=2, abnormal_every=10**9))
    rare = cohort[0]
    cohort[0] = Study(
        subject_id=rare.subject_id,
        study_id=rare.study_id,
        dicom_id=rare.dicom_id,
        official_split=rare.official_split,
        stratum=Stratum.ABNORMAL,
    )

    result = assign_splits(cohort, SEED, 10, 10)
    assert (len(result.pilot), len(result.confirm), len(result.pool)) == (10, 10, 0)
    assert _abnormal(result.pilot) + _abnormal(result.confirm) == 1


@pytest.mark.parametrize(("pilot", "confirm"), [(100, 1), (1, 100), (40, 41)])
def test_too_few_patients_is_an_error_not_a_smaller_split(pilot: int, confirm: int) -> None:
    with pytest.raises(errors.DataFileError, match="patients"):
        assign_splits(_cohort(dev=80), SEED, pilot, confirm)


def test_no_official_test_study_is_an_error() -> None:
    with pytest.raises(errors.DataFileError, match="test"):
        assign_splits(_cohort(dev=80, test=0), SEED, 5, 5)


# ---------------------------------------------------------------------------
# seed reproducibility
# ---------------------------------------------------------------------------


def test_the_same_seed_gives_the_same_splits() -> None:
    assert _assign() == _assign()


def test_input_order_does_not_change_the_splits() -> None:
    shuffled = _cohort()
    random.Random(1).shuffle(shuffled)

    assert _assign(shuffled) == _assign()


def test_another_seed_gives_other_splits() -> None:
    first, second = _assign(seed=1), _assign(seed=2)

    assert first.pilot != second.pilot
    assert first.test != second.test


def test_pilot_does_not_depend_on_the_confirm_size() -> None:
    cohort = _cohort()

    assert assign_splits(cohort, SEED, 10, 20).pilot == assign_splits(cohort, SEED, 10, 5).pilot


# ---------------------------------------------------------------------------
# the asserted checks
# ---------------------------------------------------------------------------


def _with(result: "splits.Splits", **groups: "tuple[Study, ...]") -> "splits.Splits":
    fields = {
        "pilot": result.pilot,
        "confirm": result.confirm,
        "test": result.test,
        "pool": result.pool,
        "extra_test": result.extra_test,
        "extra_pilot_confirm": result.extra_pilot_confirm,
    }
    return splits.Splits(**{**fields, **groups})


def test_check_accepts_real_splits() -> None:
    splits.check_splits(_assign())


def test_check_rejects_a_subject_in_two_splits() -> None:
    result = _assign()
    leaked = _with(result, confirm=(*result.confirm, result.pilot[0]))

    with pytest.raises(errors.DataIntegrityError, match="more than one split"):
        splits.check_splits(leaked)


def test_check_rejects_a_non_test_study_in_test() -> None:
    result = _assign()

    with pytest.raises(errors.DataIntegrityError, match="official"):
        splits.check_splits(
            _with(result, test=(*result.test, result.pool[0]), pool=result.pool[1:])
        )


def test_check_rejects_a_test_study_outside_test() -> None:
    result = _assign()

    with pytest.raises(errors.DataIntegrityError, match="official"):
        splits.check_splits(
            _with(result, pool=(*result.pool, result.test[0]), test=result.test[1:])
        )


def test_check_rejects_two_studies_of_one_patient_in_pilot() -> None:
    result = _assign()
    first = result.pilot[0]
    twin = Study(
        subject_id=first.subject_id,
        study_id="79999999",
        dicom_id="d79999999",
        official_split=first.official_split,
        stratum=first.stratum,
    )

    with pytest.raises(errors.DataIntegrityError, match="one study per patient"):
        splits.check_splits(_with(result, pilot=(*result.pilot, twin)))
