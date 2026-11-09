"""Region display names and scope, and concept zones: fixed vocabulary text the template
renderer looks up by ID (spec v0.7 §3.2; decision 0017, item 5). The scope is the region's
`scope` list then its `scope_extensions` items, which spec v0.7 §3.2 writes into the region
template (adopted, pending clinical sign-off)."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR, SPEC_VOCAB_PATH

VALIDATOR = FIXTURES_DIR / "vocab" / "validator.yaml"


def _with_regions(tmp_path: Path, changes: dict[str, dict[str, Any]]) -> Vocabulary:
    data = yaml.safe_load(VALIDATOR.read_text(encoding="utf-8"))
    for region, fields in changes.items():
        data["regions"][region].update(fields)
        for key in [k for k, v in fields.items() if v is None]:
            del data["regions"][region][key]
    path = tmp_path / "vocab.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return load_vocabulary(path)


@pytest.fixture(scope="module")
def vocab() -> Vocabulary:
    return load_vocabulary(VALIDATOR)


def test_a_region_is_shown_by_its_display_name(vocab: Vocabulary) -> None:
    assert vocab.region_display("lung_right") == "right lung"


def test_a_region_without_a_display_name_is_shown_by_its_id(tmp_path: Path) -> None:
    assert _with_regions(tmp_path, {"heart": {"display": None}}).region_display("heart") == "heart"


def test_the_scope_is_the_scope_list_then_its_extensions(tmp_path: Path) -> None:
    vocab = _with_regions(
        tmp_path,
        {
            "pleura": {
                "scope": ["pleural spaces", "costophrenic angles"],
                "scope_extensions": {"items": ["fissures", "pleural spaces"], "review": "x"},
            }
        },
    )

    # extensions follow the list; an item listed twice is given once
    assert vocab.region_scope("pleura") == ["pleural spaces", "costophrenic angles", "fissures"]


def test_a_region_without_scope_has_none(vocab: Vocabulary) -> None:
    assert vocab.region_scope("heart") == []


def test_an_unknown_region_is_a_key_error(vocab: Vocabulary) -> None:
    with pytest.raises(KeyError):
        vocab.region_display("abdomen")
    with pytest.raises(KeyError):
        vocab.region_scope("abdomen")


def test_a_concept_s_zones_are_the_findings_schema_s(vocab: Vocabulary) -> None:
    assert vocab.allowed_zones("LUNG_SPOT") == ["upper", "middle", "lower", "n/a"]
    assert vocab.allowed_zones("PLEURAL_FLUID") == ["n/a"]  # zone not applicable


def test_other_has_no_zone(vocab: Vocabulary) -> None:
    with pytest.raises(ValueError, match="zone"):
        vocab.allowed_zones("OTHER")


@pytest.mark.integrity
def test_the_draft_vocabulary_s_scope_includes_its_extensions() -> None:
    vocab = load_vocabulary(SPEC_VOCAB_PATH)
    regions = yaml.safe_load(SPEC_VOCAB_PATH.read_text(encoding="utf-8"))["regions"]

    assert vocab.region_display("airway_mediastinum") == "airway and mediastinum"
    assert vocab.region_scope("airway_mediastinum") == ["trachea", "mediastinal contours", "hila"]
    assert vocab.region_scope("pleura") == ["pleural spaces", "costophrenic angles", "diaphragm"]
    for region in vocab.region_ids():
        assert vocab.region_display(region) == regions[region]["display"]
        assert (
            vocab.region_scope(region)[: len(regions[region]["scope"])] == regions[region]["scope"]
        )
