"""Graph load/save, canonical form and graph hash (spec §3.1, §6 step 1, §12.4; decision 0008)."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from chestxpg.graph import (
    Graph,
    GraphFileError,
    canonical_json,
    check_graph_id,
    graph_sha256,
    load_graph,
    save_graph,
)
from chestxpg.graph import io as graph_io
from tests.conftest import FIXTURES_DIR

SPEC_EXAMPLE = FIXTURES_DIR / "graphs" / "valid" / "spec_3_1_example.json"


def _spec_data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(SPEC_EXAMPLE.read_text(encoding="utf-8"))
    return data


def _write(path: Path, text: str) -> Path:
    path.write_bytes(text.encode("utf-8"))
    return path


def _code(path: Path) -> str:
    with pytest.raises(GraphFileError) as exc:
        load_graph(path)
    return exc.value.code


# ---------------------------------------------------------------------------
# load and round trip
# ---------------------------------------------------------------------------


def test_spec_example_loads() -> None:
    graph = load_graph(SPEC_EXAMPLE)

    assert graph.graph_id == "seed-v1"
    assert graph.budget.max_calls == "<set from P0>"
    assert graph.vocabulary_sha256 is None


@pytest.mark.integrity
def test_save_then_load_gives_an_equal_graph(tmp_path: Path) -> None:
    graph = load_graph(SPEC_EXAMPLE)
    save_graph(graph, tmp_path / "g.json")

    assert load_graph(tmp_path / "g.json") == graph


@pytest.mark.integrity
def test_placeholders_and_nulls_round_trip_unchanged(tmp_path: Path) -> None:
    save_graph(load_graph(SPEC_EXAMPLE), tmp_path / "g.json")
    saved = json.loads((tmp_path / "g.json").read_text(encoding="utf-8"))

    assert saved["budget"] == {
        "max_calls": "<set from P0>",
        "reserved_for_guaranteed": "<computed>",
    }
    assert saved["parent_id"] is None
    assert saved["vocabulary_sha256"] is None  # nulls are kept, not dropped


def test_vocabulary_sha256_must_be_lowercase_hex(tmp_path: Path) -> None:
    good = {**_spec_data(), "vocabulary_sha256": "ab" * 32}
    assert load_graph(_write(tmp_path / "ok.json", json.dumps(good))).vocabulary_sha256 == "ab" * 32

    for bad in ["AB" * 32, "ab" * 31, "zz" * 32]:
        data = {**_spec_data(), "vocabulary_sha256": bad}
        assert _code(_write(tmp_path / "bad.json", json.dumps(data))) == "schema_invalid"


# ---------------------------------------------------------------------------
# canonical form and graph hash
# ---------------------------------------------------------------------------


def test_canonical_form_is_sorted_indented_lf_utf8_with_one_trailing_newline() -> None:
    raw = canonical_json(load_graph(SPEC_EXAMPLE))
    text = raw.decode("utf-8")

    assert text.endswith("}\n") and not text.endswith("\n\n")
    assert "\r" not in text
    assert text.startswith('{\n  "budget": {')  # keys sorted, two-space indent
    assert list(json.loads(text)) == sorted(json.loads(text))


@pytest.mark.integrity
def test_two_saves_are_byte_identical(tmp_path: Path) -> None:
    graph = load_graph(SPEC_EXAMPLE)
    save_graph(graph, tmp_path / "a.json")
    save_graph(load_graph(tmp_path / "a.json"), tmp_path / "b.json")

    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()
    assert (tmp_path / "a.json").read_bytes() == canonical_json(graph)


@pytest.mark.integrity
def test_formatting_does_not_change_canonical_bytes_or_hash(tmp_path: Path) -> None:
    data = _spec_data()
    reordered = dict(reversed(list(data.items())))
    variants = [
        json.dumps(data),
        json.dumps(reordered, indent=7),
        json.dumps(data, separators=(",", ":")),
        "\n\n  " + json.dumps(reordered, indent="\t", separators=(" ,", " :  ")) + "\r\n\n",
    ]
    graphs = [load_graph(_write(tmp_path / f"v{i}.json", t)) for i, t in enumerate(variants)]

    assert len({canonical_json(g) for g in graphs}) == 1
    assert len({graph_sha256(g) for g in graphs}) == 1
    assert graph_sha256(graphs[0]) == graph_sha256(load_graph(SPEC_EXAMPLE))


def test_hash_is_sha256_of_canonical_bytes() -> None:
    import hashlib

    graph = load_graph(SPEC_EXAMPLE)

    assert graph_sha256(graph) == hashlib.sha256(canonical_json(graph)).hexdigest()


def test_node_order_is_kept_and_changes_the_hash(tmp_path: Path) -> None:
    data = _spec_data()
    swapped = {**data, "nodes": list(reversed(data["nodes"]))}
    graph = load_graph(SPEC_EXAMPLE)
    other = load_graph(_write(tmp_path / "s.json", json.dumps(swapped)))

    assert [n.id for n in other.nodes] == ["verify", "assess_pleura"]
    assert json.loads(canonical_json(other))["nodes"][0]["id"] == "verify"
    assert graph_sha256(other) != graph_sha256(graph)


def test_any_content_change_changes_the_hash() -> None:
    graph = load_graph(SPEC_EXAMPLE)
    changed = Graph.model_validate({**graph.model_dump(), "vocabulary_version": "other"})

    assert graph_sha256(changed) != graph_sha256(graph)


# ---------------------------------------------------------------------------
# rejections
# ---------------------------------------------------------------------------


def test_duplicate_key_rejected(tmp_path: Path) -> None:
    text = SPEC_EXAMPLE.read_text(encoding="utf-8").replace(
        '"graph_id": "seed-v1",', '"graph_id": "seed-v1", "graph_id": "other",'
    )
    assert _code(_write(tmp_path / "d.json", text)) == "duplicate_key"


def test_duplicate_key_in_nested_object_rejected(tmp_path: Path) -> None:
    text = SPEC_EXAMPLE.read_text(encoding="utf-8").replace(
        '"max_revisits_per_node": 1}', '"max_revisits_per_node": 1, "allow_cycles": false}'
    )
    assert _code(_write(tmp_path / "d.json", text)) == "duplicate_key"


@pytest.mark.parametrize("text", ["", "{", "{'graph_id': 1}", "[1, 2", '{"a": NaN}'])
def test_malformed_json_rejected(tmp_path: Path, text: str) -> None:
    assert _code(_write(tmp_path / "m.json", text)) == "json_invalid"


def test_non_object_top_level_rejected(tmp_path: Path) -> None:
    assert _code(_write(tmp_path / "l.json", "[1, 2]")) == "schema_invalid"


@pytest.mark.parametrize("raw", [b"\xff\xfe{}", "﻿{}".encode()])
def test_bad_encoding_or_bom_rejected(tmp_path: Path, raw: bytes) -> None:
    (tmp_path / "e.json").write_bytes(raw)
    assert _code(tmp_path / "e.json") == "encoding"


def test_unknown_field_rejected(tmp_path: Path) -> None:
    data = {**_spec_data(), "notes": "x"}
    assert _code(_write(tmp_path / "u.json", json.dumps(data))) == "unknown_field"


def test_unknown_nested_field_rejected(tmp_path: Path) -> None:
    data = _spec_data()
    data["edges"][0]["weight"] = 2
    assert _code(_write(tmp_path / "u.json", json.dumps(data))) == "unknown_field"


@pytest.mark.parametrize("version", ["1.0", "1.2", "2", 1.1])
def test_other_schema_version_rejected(tmp_path: Path, version: object) -> None:
    data = {**_spec_data(), "schema_version": version}
    assert _code(_write(tmp_path / "v.json", json.dumps(data))) == "schema_version_unsupported"


def test_other_schema_problem_rejected(tmp_path: Path) -> None:
    data = _spec_data()
    del data["coverage_list"]
    assert _code(_write(tmp_path / "s.json", json.dumps(data))) == "schema_invalid"


UNSAFE_IDS = [
    "",
    "../evil",
    "a/b",
    "a\\b",
    "..",
    "a..b",
    ".hidden",
    "trailing.",
    "Seed-v1",  # uppercase: Windows file names ignore case
    "has space",
    "under_score",
    "_index",
    "con",
    "NUL",
    "nul",
    "com1",
    "lpt9.v2",  # reserved device name with an extension
    "a" * 65,
]


@pytest.mark.parametrize("graph_id", UNSAFE_IDS)
def test_unsafe_graph_id_rejected(graph_id: str) -> None:
    with pytest.raises(GraphFileError) as exc:
        check_graph_id(graph_id)
    assert exc.value.code == "graph_id_unsafe"


@pytest.mark.parametrize("graph_id", ["seed-v0-draft", "seed-v1", "f1-r3.k2", "a", "a" * 64])
def test_safe_graph_id_accepted(graph_id: str) -> None:
    check_graph_id(graph_id)


def test_unsafe_graph_id_rejected_on_load_and_save(tmp_path: Path) -> None:
    data = {**_spec_data(), "graph_id": "../evil"}
    assert _code(_write(tmp_path / "x.json", json.dumps(data))) == "graph_id_unsafe"

    graph = Graph.model_validate({**load_graph(SPEC_EXAMPLE).model_dump(), "graph_id": "a/b"})
    with pytest.raises(GraphFileError) as exc:
        save_graph(graph, tmp_path / "y.json")
    assert exc.value.code == "graph_id_unsafe"
    assert not (tmp_path / "y.json").exists()


# ---------------------------------------------------------------------------
# atomic save
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("failing", ["replace", "fsync"])
def test_failed_save_leaves_old_file_intact_and_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failing: str
) -> None:
    target = tmp_path / "g.json"
    target.write_bytes(b"old content\n")
    graph = load_graph(SPEC_EXAMPLE)

    def boom(*args: object, **kwargs: object) -> None:
        raise OSError("disk failure")

    monkeypatch.setattr(graph_io.os, failing, boom)
    with pytest.raises(OSError, match="disk failure"):
        save_graph(graph, target)
    monkeypatch.undo()

    assert target.read_bytes() == b"old content\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["g.json"]


def test_save_replaces_existing_file(tmp_path: Path) -> None:
    target = tmp_path / "g.json"
    target.write_bytes(b"old content\n")
    save_graph(load_graph(SPEC_EXAMPLE), target)

    assert target.read_bytes() == canonical_json(load_graph(SPEC_EXAMPLE))
    assert os.listdir(tmp_path) == ["g.json"]
