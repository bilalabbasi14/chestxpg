"""Vocabulary v0.3 as the real vocabulary (integrity; researcher decision 2026-11-24, task 3d
round 2): ENLARGED_CARDIOMEDIASTINUM and FRACTURE become pertinent negatives, so each is asked as
a yes/no question (D12) and may be written as a stateable negative (R3w); the airway read no
longer asks ENLARGED_CARDIOMEDIASTINUM. Nothing else changes from v0.2. Since the v1.0 freeze
these tests read the v0.3 file itself."""

from typing import Any

import pytest
import yaml

from chestxpg.vocab import load_vocabulary
from tests.conftest import SPEC_DIR

pytestmark = pytest.mark.integrity

V2_PATH = SPEC_DIR / "vocab_v0.2.yaml"
V3_PATH = SPEC_DIR / "vocab_v0.3.yaml"
VOCAB = load_vocabulary(V3_PATH)
V2 = load_vocabulary(V2_PATH)
NEW_NEGATIVES = {"ENLARGED_CARDIOMEDIASTINUM", "FRACTURE"}


def _raw(path: Any) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def test_the_v0_3_file_is_v0_3() -> None:
    assert VOCAB.version == "0.3.0-draft"


def test_the_two_concepts_are_asked_as_yes_no_questions() -> None:
    assert "ENLARGED_CARDIOMEDIASTINUM" in VOCAB.question_set("heart").yes_no_concepts
    assert "FRACTURE" in VOCAB.question_set("bones_soft_tissue").yes_no_concepts
    for concept in NEW_NEGATIVES:
        assert VOCAB.concept(concept).pertinent_negative is True
        assert V2.concept(concept).pertinent_negative is False


def test_only_the_heart_asks_the_cardiomediastinal_silhouette() -> None:
    asking = [
        r
        for r in VOCAB.region_ids()
        if "ENLARGED_CARDIOMEDIASTINUM" in VOCAB.question_set(r).finding_concepts
    ]
    assert asking == ["heart"]
    assert VOCAB.question_set("airway_mediastinum").finding_concepts == ["OTHER"]


def test_nothing_else_changes_from_v0_2() -> None:
    """Concepts and regions are v0.2's, but for the three recorded changes (C10 to C12)."""
    old, new = _raw(V2_PATH), _raw(V3_PATH)
    changed = {
        "ENLARGED_CARDIOMEDIASTINUM": {"pertinent_negative"},
        "FRACTURE": {"pertinent_negative"},
    }
    old_concepts = {c["id"]: c for c in old["concepts"]}
    for concept in new["concepts"]:
        before = old_concepts[concept["id"]]
        differs = {k for k in concept.keys() | before.keys() if concept.get(k) != before.get(k)}
        assert differs == changed.get(concept["id"], set()), concept["id"]
    assert len(old["concepts"]) == len(new["concepts"])
    for region, spec in new["regions"].items():
        before = old["regions"][region]
        differs = {k for k in spec.keys() | before.keys() if spec.get(k) != before.get(k)}
        assert differs == ({"asks"} if region == "airway_mediastinum" else set()), region
    keep = set(old) - {"metadata", "concepts", "regions", "open_items"}
    assert all(new[k] == old[k] for k in keep)
