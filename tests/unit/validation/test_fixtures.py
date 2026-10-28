"""Fixture-driven validator tests (spec §3.4, §4.4, §14 M3; decision 0009).

M3 acceptance: the validator rejects one hand-made violating graph per invariant (I1-I4) and
per structural check (B1-B9), and accepts the backbone and every §4.4 allowed change.
"""

from pathlib import Path

import pytest

from chestxpg.validation import CheckId, validate_file
from chestxpg.vocab import Vocabulary
from tests.unit.validation.conftest import (
    VALID_DIR,
    VALID_GRAPHS,
    failed_checks,
    invalid_fixtures,
)

pytestmark = pytest.mark.integrity


def _expected_check(path: Path) -> CheckId:
    """`<check>_<case>.json` -> CheckId."""
    return CheckId(path.stem.split("_", 1)[0])


@pytest.mark.parametrize("name", VALID_GRAPHS)
@pytest.mark.parametrize("require_hash", [False, True])
def test_valid_graph_validates_clean(
    vocab: Vocabulary, templates: frozenset[str], name: str, require_hash: bool
) -> None:
    result = validate_file(
        VALID_DIR / f"{name}.json", vocab, templates, require_vocabulary_hash=require_hash
    )

    assert result.failed == []
    assert result.skipped == []
    assert result.ok


PENDING = {"B1_two_next_edges", "B1_assess_max_calls_not_two", "B7_template_of_other_region"}


def _cases() -> list[object]:
    pending = pytest.mark.xfail(strict=True, reason="B2.1-B2.3: V7-3 rules not implemented yet")
    return [
        pytest.param(p, id=p.stem, marks=[pending] if p.stem in PENDING else [])
        for p in invalid_fixtures()
    ]


@pytest.mark.parametrize("path", _cases())
def test_invalid_fixture_fails_its_named_check_and_no_other(
    vocab: Vocabulary, templates: frozenset[str], path: Path
) -> None:
    result = validate_file(path, vocab, templates)

    assert failed_checks(result) == {_expected_check(path)}, [
        (f.check.value, f.message) for f in result.failed
    ]
    assert not result.ok


def test_every_check_has_an_invalid_fixture() -> None:
    covered = {_expected_check(p) for p in invalid_fixtures()}

    assert covered == set(CheckId)


def test_invalid_fixture_names_follow_the_convention() -> None:
    for path in invalid_fixtures():
        check, _, case = path.stem.partition("_")
        assert check in {c.value for c in CheckId}, path.name
        assert case and case == case.lower(), path.name


@pytest.mark.parametrize(
    "name",
    [
        "I1_region_deleted",  # delete the heart node with nothing else covering the heart
        "I1_conditional_assess",  # assess pleura only if lungs are abnormal
        "I1_conditional_edge",  # the unconditional-edge rule on its own
        "I2_verifier_deleted",  # delete the verifier
        "I3_writer_given_image",  # give the report writer the image
        "I4_variant_without_required_checks",  # no contradiction / provenance check
        "B9_unknown_concept_in_condition",  # condition naming a non-vocabulary concept
    ],
)
def test_every_spec_rejected_change_has_a_fixture(name: str) -> None:
    """§4.4 "Rejected change" table: each row is an invalid fixture."""
    assert any(p.stem == name for p in invalid_fixtures())
