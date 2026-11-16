"""Contract tests for the graph models (spec §3.1-3.2)."""

import json
import re

import pytest
from pydantic import ValidationError

from chestxpg.graph.models import (
    AssessRegionNode,
    Budget,
    Graph,
    NodeType,
    VerifyEvidenceNode,
)
from tests.conftest import FIXTURES_DIR, SPEC_DIR

SPEC_EXAMPLE = FIXTURES_DIR / "graphs" / "valid" / "spec_3_1_example.json"


def _load_example() -> Graph:
    return Graph.model_validate_json(SPEC_EXAMPLE.read_text(encoding="utf-8"))


def _spec_3_1_json_block() -> str:
    spec = (SPEC_DIR / "methodology_spec_v0.6.md").read_text(encoding="utf-8")
    section = spec.split("### 3.1 Schema", 1)[1].split("### 3.2", 1)[0]
    match = re.search(r"```json\n(.*?)```", section, re.S)
    assert match is not None
    return match.group(1)


@pytest.mark.integrity
def test_fixture_is_verbatim_copy_of_spec_example() -> None:
    assert json.loads(SPEC_EXAMPLE.read_text(encoding="utf-8")) == json.loads(
        _spec_3_1_json_block()
    )


def test_spec_example_parses_into_graph() -> None:
    graph = _load_example()

    assert graph.graph_id == "seed-v1"
    assert graph.parent_id is None
    assert graph.schema_version == "1.1"
    assert graph.cycle_policy.allow_cycles is True
    assert graph.cycle_policy.max_revisits_per_node == 1
    assert len(graph.coverage_list) == 7
    assert len(graph.nodes) == 2
    assert len(graph.edges) == 1


def test_nodes_are_discriminated_on_type() -> None:
    assess, verify = _load_example().nodes

    assert isinstance(assess, AssessRegionNode)
    assert assess.type is NodeType.ASSESS_REGION
    assert assess.covers == ["pleura"]
    assert assess.input == "full_image"
    assert assess.prompt_template == "assess_region:pleura"
    assert assess.max_calls == 2

    assert isinstance(verify, VerifyEvidenceNode)
    assert verify.variant == "V1_independent_support"


def test_edge_fields() -> None:
    (edge,) = _load_example().edges

    assert edge.source == "assess_pleura"
    assert edge.target == "zoom_pleura_left"
    assert edge.relation == "TRIGGERS"
    assert edge.condition is not None
    assert edge.guidance is not None
    assert edge.pitfalls is not None


def test_edge_without_condition_is_unconditional() -> None:
    graph = _load_example()
    data = graph.model_dump(mode="json")
    data["edges"][0].pop("condition")

    assert Graph.model_validate(data).edges[0].condition is None


def test_node_types_match_spec_node_library() -> None:
    assert {t.value for t in NodeType} == {
        "START",
        "END",
        "QUALITY_CHECK",
        "ASSESS_REGION",
        "DECIDE",
        "ZOOM",
        "SECOND_READ",
        "PROBE",
        "RECORD",
        "VERIFY_EVIDENCE",
        "GENERATE_REPORT",
        "FINAL_CHECK",
    }


@pytest.mark.parametrize("node_type", [t.value for t in NodeType])
def test_every_node_type_has_a_model(node_type: str) -> None:
    data = _load_example().model_dump(mode="json")
    data["nodes"] = [{"id": "n", "type": node_type}]
    # Only checks that the discriminator knows the tag; required per-type fields may fail.
    try:
        Graph.model_validate(data)
    except ValidationError as exc:
        assert not any(err["type"] == "union_tag_invalid" for err in exc.errors())


def test_generate_report_node_has_no_image_input_field() -> None:
    """I3 is enforced by the schema: GENERATE_REPORT cannot carry an input."""
    data = _load_example().model_dump(mode="json")
    data["nodes"].append({"id": "gen", "type": "GENERATE_REPORT", "input": "full_image"})

    with pytest.raises(ValidationError):
        Graph.model_validate(data)


def test_unknown_fields_are_rejected() -> None:
    data = _load_example().model_dump(mode="json")
    data["unexpected"] = 1

    with pytest.raises(ValidationError):
        Graph.model_validate(data)


def test_graph_is_immutable() -> None:
    graph = _load_example()

    with pytest.raises(ValidationError):
        graph.graph_id = "other"  # type: ignore[misc]


def test_graph_nodes_and_edges_are_tuples() -> None:
    graph = _load_example()

    assert isinstance(graph.nodes, tuple)
    assert isinstance(graph.edges, tuple)
    assert isinstance(json.loads(graph.model_dump_json())["nodes"], list)  # JSON unchanged


def test_budget_placeholders_round_trip_unchanged() -> None:
    """B5 must later reject unresolved placeholders, so they must survive parsing."""
    graph = _load_example()

    assert graph.budget.max_calls == "<set from P0>"
    assert graph.budget.reserved_for_guaranteed == "<computed>"

    dumped = json.loads(graph.model_dump_json())
    assert dumped["budget"] == {
        "max_calls": "<set from P0>",
        "reserved_for_guaranteed": "<computed>",
    }
    assert Graph.model_validate(dumped) == graph


def test_budget_accepts_integers() -> None:
    budget = Budget(max_calls=40, reserved_for_guaranteed=12)

    assert budget.max_calls == 40
    assert budget.reserved_for_guaranteed == 12


@pytest.mark.parametrize("value", ["40", "set from P0", "<>", ""])
def test_budget_rejects_non_placeholder_strings(value: str) -> None:
    with pytest.raises(ValidationError):
        Budget(max_calls=value, reserved_for_guaranteed=0)


# -- SECOND_READ target concepts (decision 0019) ---------------------------------------

TARGETS = "SECOND_READ has no target concepts yet"


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_second_read_targets_default_to_none_so_older_files_still_load() -> None:
    from chestxpg.graph.models import SecondReadNode

    node = SecondReadNode.model_validate({"id": "sr", "type": "SECOND_READ"})

    assert node.concepts == []


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_second_read_keeps_its_target_concepts_in_order() -> None:
    from chestxpg.graph.models import SecondReadNode

    data = {"id": "sr", "type": "SECOND_READ", "concepts": ["B", "A"]}
    node = SecondReadNode.model_validate(data)

    assert node.concepts == ["B", "A"]
    assert node.model_dump(mode="json") == data
