"""Code enums must equal `enums` in the spec vocabulary (integrity)."""

from enum import StrEnum
from typing import Any

import pytest
import yaml

from chestxpg.enums import (
    Assertion,
    ConceptKind,
    ConceptQueryStatus,
    ConceptStatus,
    RegionStatus,
    Side,
    Zone,
)
from chestxpg.state import OTHER_CONCEPT_ID
from tests.conftest import SPEC_VOCAB_PATH

pytestmark = pytest.mark.integrity


def _vocab() -> dict[str, Any]:
    with SPEC_VOCAB_PATH.open(encoding="utf-8") as f:
        data: dict[str, Any] = yaml.safe_load(f)
    return data


@pytest.mark.parametrize(
    ("vocab_key", "enum_cls"),
    [
        ("assertion", Assertion),
        ("side", Side),
        ("zone", Zone),
        ("region_status", RegionStatus),
        ("concept_query_status", ConceptQueryStatus),
        ("concept_status", ConceptStatus),
        ("concept_kind", ConceptKind),
    ],
)
def test_code_enum_equals_vocab_enum(vocab_key: str, enum_cls: type[StrEnum]) -> None:
    assert [m.value for m in enum_cls] == _vocab()["enums"][vocab_key]


def test_other_concept_constant_matches_vocab() -> None:
    (other,) = [c for c in _vocab()["concepts"] if c["id"] == OTHER_CONCEPT_ID]

    assert other["status"] == "other"
    assert "absent" not in other["constraints"]["assertions"]
