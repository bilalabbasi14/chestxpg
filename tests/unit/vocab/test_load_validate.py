"""Loading and validation of vocabulary files (spec §4.5, §12.3; decision 0004)."""

from pathlib import Path

import pytest
import yaml

from chestxpg.enums import ConceptKind, ConceptStatus
from chestxpg.vocab import Concept, Vocabulary, VocabularyError, load_vocabulary
from tests.unit.vocab.conftest import VALID_MINIMAL, invalid_fixture

# problem code -> substrings the problem message must contain (the offending items)
INVALID_CASES: dict[str, list[str]] = {
    "duplicate_concept_id": ["IOTA"],
    "owner_region_unknown": ["ALPHA", "region_nowhere"],
    "asks_not_active": ["region_mixed", "IOTA"],
    "chexpert_label_unknown": ["ETA", "Label Z"],
    "gate_labels_not_subset": ["Label Q"],
    "inverse_map_inconsistent": ["Label A", "EPSILON"],
    "other_missing": [],
    "other_allows_absent": ["absent"],
    "limitation_sentence_missing": ["region_none"],
    "hard_rules_missing": ["R7"],
    "enum_mismatch": ["zone", "posterior"],
    "duplicate_key": ["region_none"],
    "pertinent_negative_missing": ["BETA"],
    "asks_duplicate": ["region_none", "EPSILON"],
    "secondary_region_unknown": ["BETA", "region_elsewhere"],
    "value_not_in_enum": ["DELTA", "sideways"],
    "side_intersection_empty": ["region_none", "EPSILON"],
}


def _codes(err: VocabularyError) -> set[str]:
    return {p.code for p in err.problems}


# ---------------------------------------------------------------------------
# rejection: one fixture per check, each naming the problem
# ---------------------------------------------------------------------------


@pytest.mark.integrity
@pytest.mark.parametrize(("code", "details"), INVALID_CASES.items(), ids=INVALID_CASES.keys())
def test_invalid_fixture_is_rejected_naming_the_problem(code: str, details: list[str]) -> None:
    with pytest.raises(VocabularyError) as exc:
        load_vocabulary(invalid_fixture(code))

    assert _codes(exc.value) == {code}
    (problem,) = exc.value.problems
    for detail in details:
        assert detail in problem.message
    assert code in str(exc.value)


def test_all_problems_are_collected() -> None:
    with pytest.raises(VocabularyError) as exc:
        load_vocabulary(invalid_fixture("multiple"))

    assert _codes(exc.value) == {"duplicate_concept_id", "limitation_sentence_missing"}


def test_vocabulary_error_is_a_value_error() -> None:
    assert issubclass(VocabularyError, ValueError)


def test_constructor_validates() -> None:
    with pytest.raises(VocabularyError):
        Vocabulary({})


def test_constructor_accepts_valid_mapping() -> None:
    data = yaml.safe_load(VALID_MINIMAL.read_text(encoding="utf-8"))

    assert Vocabulary(data).region_ids() == [
        "region_right",
        "region_left",
        "region_mixed",
        "region_none",
    ]


@pytest.mark.parametrize("text", ["- a\n- list\n", "regions: [unclosed\n", ""])
def test_non_mapping_or_malformed_yaml_is_rejected(tmp_path: Path, text: str) -> None:
    path = tmp_path / "vocab.yaml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(VocabularyError) as exc:
        load_vocabulary(path)

    assert _codes(exc.value) == {"yaml_invalid"}


@pytest.mark.integrity
def test_valid_fixture_loads() -> None:
    load_vocabulary(VALID_MINIMAL)


# ---------------------------------------------------------------------------
# accessors
# ---------------------------------------------------------------------------


def test_region_ids_in_file_order(vocab: Vocabulary) -> None:
    assert vocab.region_ids() == ["region_right", "region_left", "region_mixed", "region_none"]


def test_active_concept_ids_in_file_order(vocab: Vocabulary) -> None:
    assert vocab.active_concept_ids() == ["ALPHA", "BETA", "GAMMA", "DELTA", "EPSILON"]


def test_concept_fields_from_file(vocab: Vocabulary) -> None:
    assert vocab.concept("GAMMA") == Concept(
        id="GAMMA",
        status=ConceptStatus.ACTIVE,
        kind=ConceptKind.FINDING,
        display="gamma",
        owner_region="region_mixed",
        secondary_regions=["region_right", "region_left"],
        pertinent_negative=True,
        chexpert_label="Label C",
    )


def test_pertinent_negative_read_from_value(vocab: Vocabulary) -> None:
    assert vocab.concept("ALPHA").pertinent_negative is True
    assert vocab.concept("BETA").pertinent_negative is False


@pytest.mark.parametrize(
    ("concept_id", "status"),
    [
        ("ZETA", ConceptStatus.MAPPING_ONLY),
        ("ETA", ConceptStatus.EXCLUDED),
        ("THETA", ConceptStatus.DERIVED),
        ("IOTA", ConceptStatus.CANDIDATE),
        ("OTHER", ConceptStatus.OTHER),
    ],
)
def test_inactive_concepts_are_looked_up_with_status(
    vocab: Vocabulary, concept_id: str, status: ConceptStatus
) -> None:
    concept = vocab.concept(concept_id)

    assert concept.status is status
    assert concept.pertinent_negative is False


def test_unknown_concept_raises_key_error(vocab: Vocabulary) -> None:
    with pytest.raises(KeyError):
        vocab.concept("NOPE")
