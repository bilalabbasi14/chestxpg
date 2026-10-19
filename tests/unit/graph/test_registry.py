"""Graph registry: canonical files, deterministic index, lineage, tamper checks, freeze.

Spec §6 step 1, §7.1, §7.6, §12.3, §12.4; decision 0008. Every test uses `tmp_path`, never
the real `graphs/`.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from chestxpg.graph import (
    Graph,
    GraphError,
    GraphRegistry,
    GraphStatus,
    RegistryError,
    canonical_json,
    graph_sha256,
    load_graph,
)
from tests.conftest import FIXTURES_DIR

SPEC_EXAMPLE = FIXTURES_DIR / "graphs" / "valid" / "spec_3_1_example.json"
VOCAB_HASH = "0123456789abcdef" * 4


def _graph(graph_id: str = "seed-v0-draft", parent_id: str | None = None, **changes: Any) -> Graph:
    data = {**load_graph(SPEC_EXAMPLE).model_dump(), "graph_id": graph_id, "parent_id": parent_id}
    data.update(changes)
    return Graph.model_validate(data)


def _runnable(graph_id: str = "seed-v0-draft", parent_id: str | None = None) -> Graph:
    """A graph freeze() accepts: vocabulary hash recorded, integer budget."""
    return _graph(
        graph_id,
        parent_id,
        vocabulary_sha256=VOCAB_HASH,
        budget={"max_calls": 40, "reserved_for_guaranteed": 12},
    )


def _code(exc_info: pytest.ExceptionInfo[GraphError]) -> str:
    return exc_info.value.code


@pytest.fixture
def registry(tmp_path: Path) -> GraphRegistry:
    return GraphRegistry(tmp_path / "graphs")


# ---------------------------------------------------------------------------
# register / get / ids
# ---------------------------------------------------------------------------


def test_register_then_get(registry: GraphRegistry) -> None:
    graph = _graph()
    entry = registry.register(graph)

    assert registry.get("seed-v0-draft") == graph
    assert entry.graph_id == "seed-v0-draft"
    assert entry.parent_id is None
    assert entry.sha256 == graph_sha256(graph)
    assert entry.vocabulary_version == graph.vocabulary_version
    assert entry.vocabulary_sha256 is None
    assert entry.status is GraphStatus.DRAFT
    assert registry.entry("seed-v0-draft") == entry
    assert registry.ids() == ["seed-v0-draft"]


def test_registered_file_is_canonical(registry: GraphRegistry) -> None:
    graph = _graph()
    registry.register(graph)

    assert (registry.root / "seed-v0-draft.json").read_bytes() == canonical_json(graph)


def test_add_keeps_the_phase0_signature(registry: GraphRegistry) -> None:
    assert registry.add(_graph()) is None
    assert registry.ids() == ["seed-v0-draft"]


def test_reregistering_identical_content_is_a_no_op(registry: GraphRegistry) -> None:
    registry.register(_graph())
    index_before = (registry.root / "_index.json").read_bytes()
    file_before = (registry.root / "seed-v0-draft.json").read_bytes()

    registry.register(_graph())

    assert (registry.root / "_index.json").read_bytes() == index_before
    assert (registry.root / "seed-v0-draft.json").read_bytes() == file_before


def test_conflicting_reregister_refused(registry: GraphRegistry) -> None:
    registry.register(_graph())
    with pytest.raises(RegistryError) as exc:
        registry.register(_graph(vocabulary_version="something else"))

    assert _code(exc) == "graph_id_conflict"
    assert registry.get("seed-v0-draft") == _graph()


def test_missing_parent_refused(registry: GraphRegistry) -> None:
    with pytest.raises(RegistryError) as exc:
        registry.register(_graph("child-a", parent_id="seed-v0-draft"))

    assert _code(exc) == "parent_missing"
    assert registry.ids() == []


def test_self_parent_refused(registry: GraphRegistry) -> None:
    with pytest.raises(RegistryError) as exc:
        registry.register(_graph("loop", parent_id="loop"))
    assert _code(exc) == "parent_missing"


def test_unknown_graph_id_raises(registry: GraphRegistry) -> None:
    for call in (registry.get, registry.entry, registry.lineage, registry.freeze):
        with pytest.raises(RegistryError) as exc:
            call("nothing-here")
        assert _code(exc) == "not_registered"


@pytest.mark.parametrize("graph_id", ["../evil", "a/b", "con", "Seed"])
def test_unsafe_graph_id_refused_by_registry(registry: GraphRegistry, graph_id: str) -> None:
    with pytest.raises(GraphError) as exc:
        registry.register(_graph(graph_id))
    assert _code(exc) == "graph_id_unsafe"

    with pytest.raises(GraphError) as exc:
        registry.get(graph_id)
    assert _code(exc) == "graph_id_unsafe"


def test_orphan_file_with_same_content_is_adopted(registry: GraphRegistry) -> None:
    """A crash between writing the graph file and the index is repaired by re-registering."""
    registry.root.mkdir(parents=True)
    (registry.root / "seed-v0-draft.json").write_bytes(canonical_json(_graph()))

    registry.register(_graph())

    assert registry.ids() == ["seed-v0-draft"]


def test_orphan_file_with_other_content_is_refused(registry: GraphRegistry) -> None:
    registry.root.mkdir(parents=True)
    (registry.root / "seed-v0-draft.json").write_bytes(b"{}\n")

    with pytest.raises(RegistryError) as exc:
        registry.register(_graph())
    assert _code(exc) == "graph_id_conflict"
    assert (registry.root / "seed-v0-draft.json").read_bytes() == b"{}\n"


def test_empty_registry(registry: GraphRegistry) -> None:
    assert registry.ids() == []
    assert not registry.root.exists()  # reading never creates files


# ---------------------------------------------------------------------------
# lineage
# ---------------------------------------------------------------------------


def test_lineage_runs_from_graph_back_to_seed(registry: GraphRegistry) -> None:
    registry.register(_graph("seed-v0-draft"))
    registry.register(_graph("f1-r1", parent_id="seed-v0-draft"))
    registry.register(_graph("f1-r2", parent_id="f1-r1"))
    registry.register(_graph("f2-r1", parent_id="seed-v0-draft"))

    assert registry.lineage("f1-r2") == ["f1-r2", "f1-r1", "seed-v0-draft"]
    assert registry.lineage("f2-r1") == ["f2-r1", "seed-v0-draft"]
    assert registry.lineage("seed-v0-draft") == ["seed-v0-draft"]


def test_lineage_cycle_in_a_tampered_index_is_detected(registry: GraphRegistry) -> None:
    registry.register(_graph("a"))
    registry.register(_graph("b", parent_id="a"))
    index_path = registry.root / "_index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index["graphs"][0]["parent_id"] = "b"  # a -> b -> a
    index_path.write_text(json.dumps(index), encoding="utf-8")

    with pytest.raises(RegistryError) as exc:
        registry.lineage("b")
    assert _code(exc) == "lineage_cycle"


# ---------------------------------------------------------------------------
# index file
# ---------------------------------------------------------------------------


def test_index_is_deterministic_whatever_the_registration_order(tmp_path: Path) -> None:
    seed, child, other = (
        _graph("seed-v0-draft"),
        _graph("b-child", "seed-v0-draft"),
        _graph("a-other"),
    )
    first = GraphRegistry(tmp_path / "one")
    for graph in (seed, child, other):
        first.register(graph)
    second = GraphRegistry(tmp_path / "two")
    for graph in (other, seed, child):
        second.register(graph)

    one = (first.root / "_index.json").read_bytes()
    assert one == (second.root / "_index.json").read_bytes()
    index = json.loads(one)
    assert [g["graph_id"] for g in index["graphs"]] == ["a-other", "b-child", "seed-v0-draft"]
    assert index["registry_format"] == 1
    assert one.endswith(b"}\n") and b"\r" not in one


def test_index_rows_hold_the_documented_columns(registry: GraphRegistry) -> None:
    registry.register(_runnable())
    (row,) = json.loads((registry.root / "_index.json").read_text(encoding="utf-8"))["graphs"]

    assert row == {
        "graph_id": "seed-v0-draft",
        "parent_id": None,
        "sha256": graph_sha256(_runnable()),
        "status": "draft",
        "vocabulary_sha256": VOCAB_HASH,
        "vocabulary_version": _runnable().vocabulary_version,
    }


def test_corrupt_index_is_reported(registry: GraphRegistry) -> None:
    registry.register(_graph())
    (registry.root / "_index.json").write_text('{"registry_format": 1, "graphs": [', "utf-8")

    with pytest.raises(RegistryError) as exc:
        registry.ids()
    assert _code(exc) == "index_invalid"


# ---------------------------------------------------------------------------
# tamper detection
# ---------------------------------------------------------------------------


@pytest.mark.integrity
@pytest.mark.parametrize(
    "edit",
    [
        lambda b: b.replace(b"Re-examine", b"Re-check"),  # content edit
        lambda b: b.replace(b"\n", b"\r\n"),  # line endings only
        lambda b: b + b"\n",  # whitespace only
    ],
    ids=["content", "line-endings", "whitespace"],
)
def test_verify_and_get_detect_an_edited_file(registry: GraphRegistry, edit: Any) -> None:
    registry.register(_graph())
    path = registry.root / "seed-v0-draft.json"
    assert registry.verify("seed-v0-draft") is True

    path.write_bytes(edit(path.read_bytes()))

    assert registry.verify("seed-v0-draft") is False
    with pytest.raises(RegistryError) as exc:
        registry.get("seed-v0-draft")
    assert _code(exc) == "hash_mismatch"


@pytest.mark.integrity
def test_verify_detects_a_missing_file(registry: GraphRegistry) -> None:
    registry.register(_graph())
    (registry.root / "seed-v0-draft.json").unlink()

    assert registry.verify("seed-v0-draft") is False


@pytest.mark.integrity
def test_verify_detects_a_file_swapped_under_another_name(registry: GraphRegistry) -> None:
    registry.register(_graph("a"))
    registry.register(_graph("b"))
    index_path = registry.root / "_index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index["graphs"][1]["sha256"] = index["graphs"][0]["sha256"]  # b's row now claims a's hash
    index_path.write_text(json.dumps(index), encoding="utf-8")
    (registry.root / "b.json").write_bytes((registry.root / "a.json").read_bytes())

    assert registry.verify("b") is False


@pytest.mark.integrity
def test_reregister_does_not_hide_tampering(registry: GraphRegistry) -> None:
    registry.register(_graph())
    path = registry.root / "seed-v0-draft.json"
    path.write_bytes(path.read_bytes() + b"\n")

    with pytest.raises(RegistryError) as exc:
        registry.register(_graph())
    assert _code(exc) == "hash_mismatch"


# ---------------------------------------------------------------------------
# freeze
# ---------------------------------------------------------------------------


def test_freeze_sets_status_frozen(registry: GraphRegistry) -> None:
    registry.register(_runnable())
    entry = registry.freeze("seed-v0-draft")

    assert entry.status is GraphStatus.FROZEN
    assert registry.entry("seed-v0-draft").status is GraphStatus.FROZEN


@pytest.mark.integrity
def test_freeze_refuses_a_graph_without_vocabulary_hash(registry: GraphRegistry) -> None:
    registry.register(_graph(budget={"max_calls": 40, "reserved_for_guaranteed": 12}))

    with pytest.raises(RegistryError) as exc:
        registry.freeze("seed-v0-draft")
    assert _code(exc) == "vocabulary_hash_missing"
    assert registry.entry("seed-v0-draft").status is GraphStatus.DRAFT


@pytest.mark.integrity
@pytest.mark.parametrize(
    "budget",
    [
        {"max_calls": "<set from P0>", "reserved_for_guaranteed": 12},
        {"max_calls": 40, "reserved_for_guaranteed": "<computed>"},
    ],
)
def test_freeze_refuses_a_placeholder_budget(
    registry: GraphRegistry, budget: dict[str, Any]
) -> None:
    registry.register(_graph(vocabulary_sha256=VOCAB_HASH, budget=budget))

    with pytest.raises(RegistryError) as exc:
        registry.freeze("seed-v0-draft")
    assert _code(exc) == "budget_unresolved"
    assert registry.entry("seed-v0-draft").status is GraphStatus.DRAFT


@pytest.mark.integrity
def test_freeze_refuses_a_tampered_file(registry: GraphRegistry) -> None:
    registry.register(_runnable())
    path = registry.root / "seed-v0-draft.json"
    path.write_bytes(path.read_bytes() + b"\n")

    with pytest.raises(RegistryError) as exc:
        registry.freeze("seed-v0-draft")
    assert _code(exc) == "hash_mismatch"
    assert registry.entry("seed-v0-draft").status is GraphStatus.DRAFT


def test_refreeze_is_a_no_op(registry: GraphRegistry) -> None:
    registry.register(_runnable())
    first = registry.freeze("seed-v0-draft")
    index_before = (registry.root / "_index.json").read_bytes()

    assert registry.freeze("seed-v0-draft") == first
    assert (registry.root / "_index.json").read_bytes() == index_before


@pytest.mark.integrity
def test_freeze_does_not_change_the_graph_hash_or_file(registry: GraphRegistry) -> None:
    graph = _runnable()
    registry.register(graph)
    path = registry.root / "seed-v0-draft.json"
    file_before = path.read_bytes()

    entry = registry.freeze("seed-v0-draft")

    assert path.read_bytes() == file_before
    assert entry.sha256 == graph_sha256(graph) == graph_sha256(registry.get("seed-v0-draft"))
    assert registry.verify("seed-v0-draft") is True


def test_frozen_graph_cannot_be_replaced(registry: GraphRegistry) -> None:
    registry.register(_runnable())
    registry.freeze("seed-v0-draft")

    registry.register(_runnable())  # identical content: still a no-op
    assert registry.entry("seed-v0-draft").status is GraphStatus.FROZEN
    with pytest.raises(RegistryError) as exc:
        registry.register(_graph(vocabulary_sha256=VOCAB_HASH))
    assert _code(exc) == "graph_id_conflict"
