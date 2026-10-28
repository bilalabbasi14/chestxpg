"""validate_and_freeze: freeze only on a clean validation (spec §6 step 1; decisions 0008, 0009)."""

from pathlib import Path
from typing import Any

import pytest

from chestxpg.graph import GraphRegistry, GraphStatus
from chestxpg.validation import CheckId, GraphValidationError, validate_and_freeze
from chestxpg.vocab import Vocabulary
from tests.unit.validation.conftest import backbone_data, find_node, graph_from, own_reserve

pytestmark = pytest.mark.integrity


def _register(tmp_path: Path, data: dict[str, Any]) -> GraphRegistry:
    registry = GraphRegistry(tmp_path / "graphs")
    registry.register(graph_from(data))
    return registry


def test_clean_graph_is_frozen(
    tmp_path: Path, vocab: Vocabulary, templates: frozenset[str]
) -> None:
    registry = _register(tmp_path, backbone_data())

    entry = validate_and_freeze(registry, "backbone", vocab, templates)

    assert entry.status is GraphStatus.FROZEN
    assert registry.entry("backbone").status is GraphStatus.FROZEN


def test_invalid_graph_is_refused_and_stays_draft(
    tmp_path: Path, vocab: Vocabulary, templates: frozenset[str]
) -> None:
    data = backbone_data()
    find_node(data, "final")["variant"] = "F5_no_provenance"  # I4
    own_reserve(data, vocab)  # an unknown variant costs the most, which moves the reserve
    registry = _register(tmp_path, data)

    with pytest.raises(GraphValidationError) as exc:
        validate_and_freeze(registry, "backbone", vocab, templates)

    assert {f.check for f in exc.value.result.failed} == {CheckId.I4}
    assert registry.entry("backbone").status is GraphStatus.DRAFT


def test_draft_graph_without_vocabulary_hash_is_refused(
    tmp_path: Path, vocab: Vocabulary, templates: frozenset[str]
) -> None:
    """validate_and_freeze always requires the vocabulary hash (B9)."""
    data = backbone_data()
    data["vocabulary_sha256"] = None
    registry = _register(tmp_path, data)

    with pytest.raises(GraphValidationError) as exc:
        validate_and_freeze(registry, "backbone", vocab, templates)

    assert {f.check for f in exc.value.result.failed} == {CheckId.B9}
    assert registry.entry("backbone").status is GraphStatus.DRAFT


def test_tampered_graph_is_refused_before_validation(
    tmp_path: Path, vocab: Vocabulary, templates: frozenset[str]
) -> None:
    registry = _register(tmp_path, backbone_data())
    path = registry.root / "backbone.json"
    path.write_bytes(path.read_bytes() + b"\n")

    with pytest.raises(Exception, match="hash_mismatch"):
        validate_and_freeze(registry, "backbone", vocab, templates)
    assert registry.entry("backbone").status is GraphStatus.DRAFT
