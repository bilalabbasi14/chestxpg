"""Shared fixtures for validator tests: the validator fixture vocabulary, template library and
graph fixtures (`tests/fixtures/graphs/`)."""

import json
from pathlib import Path
from typing import Any

import pytest

from chestxpg.executor import reserve_at_start
from chestxpg.graph import Graph
from chestxpg.validation import CheckId, ValidationResult
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR

GRAPHS = FIXTURES_DIR / "graphs"
VALID_DIR = GRAPHS / "valid"
INVALID_DIR = GRAPHS / "invalid"
TEMPLATES_PATH = GRAPHS / "templates.txt"
CLASSIFIER_TABLE_PATH = GRAPHS / "classifier_table.yaml"
VOCAB_PATH = FIXTURES_DIR / "vocab" / "validator.yaml"

# Hand-made valid graphs: the §4.4 backbone and one per §4.4 "allowed change".
# (valid/spec_3_1_example.json is schema-valid but a partial graph; it is tested separately.)
VALID_GRAPHS = [
    "backbone",
    "merged_lungs",
    "split_pleura",
    "reordered_regions",
    "no_quality_check",
    "verifier_v2",
    "decide_zoom_record_loop",  # B4: cycle through DECIDE and RECORD with an optional node
    "second_read_heart",  # B9: a SECOND_READ with its target concept (decision 0019)
]


@pytest.fixture(scope="session")
def vocab() -> Vocabulary:
    return load_vocabulary(VOCAB_PATH)


@pytest.fixture(scope="session")
def classifier_concepts(vocab: Vocabulary) -> frozenset[str]:
    """The concepts of the fixture classifier table, for B9's SECOND_READ check."""
    from chestxpg.executor.runners import load_classifier_table

    return frozenset(
        row.concept for row in load_classifier_table(CLASSIFIER_TABLE_PATH, vocab).values()
    )


@pytest.fixture(scope="session")
def templates() -> frozenset[str]:
    return frozenset(TEMPLATES_PATH.read_text(encoding="utf-8").split())


def backbone_data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((VALID_DIR / "backbone.json").read_text(encoding="utf-8"))
    return data


def graph_from(data: dict[str, Any]) -> Graph:
    return Graph.model_validate(data)


def own_reserve(data: dict[str, Any], vocab: Vocabulary) -> dict[str, Any]:
    """`data` with the reserve at START it now has (V7-13): what the graph builder writes,
    for a test whose edit changes the guaranteed nodes' costs (e.g. the final check)."""
    data["budget"]["reserved_for_guaranteed"] = 0
    data["budget"]["reserved_for_guaranteed"] = reserve_at_start(graph_from(data), vocab)
    return data


def find_node(data: dict[str, Any], node_id: str) -> dict[str, Any]:
    (node,) = [n for n in data["nodes"] if n["id"] == node_id]
    return node


def find_edge(data: dict[str, Any], source: str, target: str) -> dict[str, Any]:
    (edge,) = [e for e in data["edges"] if e["source"] == source and e["target"] == target]
    return edge


def failed_checks(result: ValidationResult) -> set[CheckId]:
    return {f.check for f in result.failed}


def invalid_fixtures() -> list[Path]:
    return sorted(INVALID_DIR.glob("*.json"))
