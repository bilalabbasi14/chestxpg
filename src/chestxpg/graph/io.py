"""Graph load/save in canonical form, and the graph hash (spec §3.1, §6 step 1, §12.4).

Canonical form (decision 0008): `graph.model_dump(mode="json")` serialised with sorted
object keys, two-space indent, separators `", "`/`": "`, non-ASCII kept, UTF-8, LF line
endings and exactly one trailing newline. List order is kept: node order is meaningful
(region order is evolvable, E4). Nulls are kept: `parent_id: null` and `condition: null`
carry meaning. The graph hash is the SHA-256 of these bytes, so the same graph has the same
hash whatever the formatting of the file it came from.
"""

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from chestxpg.graph.errors import GraphFileError
from chestxpg.graph.models import Graph

SUPPORTED_SCHEMA_VERSION = "1.1"

# A graph_id becomes a file name: lowercase alphanumeric segments joined by single `.` or
# `-`. No separators, `..`, leading dot, spaces or underscores (`_index.json` is reserved),
# lowercase only because Windows file names ignore case.
GRAPH_ID_PATTERN = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")
MAX_GRAPH_ID_LENGTH = 64
# Windows device names, reserved even with an extension ("nul.json", "con.v1.json").
_WINDOWS_RESERVED = frozenset(
    {"con", "prn", "aux", "nul"} | {f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10)}
)
_BOM = "﻿"


def check_graph_id(graph_id: str) -> None:
    """Raise `GraphFileError("graph_id_unsafe")` unless `graph_id` is a safe file name."""
    if (
        len(graph_id) > MAX_GRAPH_ID_LENGTH
        or not GRAPH_ID_PATTERN.fullmatch(graph_id)
        or graph_id.split(".")[0] in _WINDOWS_RESERVED
    ):
        raise GraphFileError(
            "graph_id_unsafe",
            f"{graph_id!r} is not a safe graph_id (lowercase a-z, 0-9, single '.' or '-' "
            f"between them, at most {MAX_GRAPH_ID_LENGTH} characters, no reserved name)",
        )


def canonical_bytes(data: Any) -> bytes:
    """The canonical JSON encoding of plain JSON data (also used for the registry index)."""
    text = json.dumps(data, sort_keys=True, indent=2, separators=(",", ": "), ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def canonical_json(graph: Graph) -> bytes:
    """The graph's canonical serialisation."""
    return canonical_bytes(graph.model_dump(mode="json"))


def graph_sha256(graph: Graph) -> str:
    """SHA-256 (hex) of the canonical serialisation."""
    return hashlib.sha256(canonical_json(graph)).hexdigest()


def read_strict_json(path: Path, error: Callable[[str, str], Exception]) -> Any:
    """Parse a JSON file strictly: UTF-8 without BOM, no duplicate keys, no NaN/Infinity.

    Problems are raised as `error(code, message)` with code `encoding`, `json_invalid` or
    `duplicate_key`.
    """
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise error("encoding", f"{path.name} is not valid UTF-8: {e}") from None
    if text.startswith(_BOM):
        raise error("encoding", f"{path.name} starts with a byte-order mark")
    try:
        return json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except _DuplicateKey as e:
        raise error("duplicate_key", f"{path.name}: duplicate key {e.key!r}") from None
    except (json.JSONDecodeError, _BadConstant) as e:
        raise error("json_invalid", f"{path.name}: {e}") from None


def load_graph(path: Path) -> Graph:
    """Load a graph file. Raises `GraphFileError` with code `encoding`, `json_invalid`,
    `duplicate_key`, `schema_version_unsupported`, `unknown_field`, `schema_invalid` or
    `graph_id_unsafe`."""
    data = read_strict_json(path, GraphFileError)
    if not isinstance(data, dict):
        raise GraphFileError("schema_invalid", f"{path.name}: top level is not a JSON object")
    if "schema_version" in data and data["schema_version"] != SUPPORTED_SCHEMA_VERSION:
        raise GraphFileError(
            "schema_version_unsupported",
            f"{path.name}: schema_version {data['schema_version']!r}, "
            f"supported: {SUPPORTED_SCHEMA_VERSION!r}",
        )
    try:
        graph = Graph.model_validate(data)
    except ValidationError as e:
        unknown = [err for err in e.errors() if err["type"] == "extra_forbidden"]
        if unknown:
            fields = ", ".join(".".join(str(p) for p in err["loc"]) for err in unknown)
            raise GraphFileError(
                "unknown_field", f"{path.name}: unknown field(s) {fields}"
            ) from None
        raise GraphFileError("schema_invalid", f"{path.name}: {e}") from None
    check_graph_id(graph.graph_id)
    if graph.parent_id is not None:
        check_graph_id(graph.parent_id)
    return graph


def save_graph(graph: Graph, path: Path) -> None:
    """Write the canonical serialisation atomically (temp file in the same directory, fsync,
    then rename); on any failure the previous file is left as it was."""
    check_graph_id(graph.graph_id)
    if graph.parent_id is not None:
        check_graph_id(graph.parent_id)
    write_atomic(path, canonical_json(graph))


def write_atomic(path: Path, data: bytes) -> None:
    """Replace `path` with `data` atomically; the directory must exist."""
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


class _DuplicateKey(Exception):
    def __init__(self, key: str) -> None:
        self.key = key


class _BadConstant(ValueError):
    pass


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey(key)
        result[key] = value
    return result


def _no_constant(name: str) -> Any:
    raise _BadConstant(f"{name} is not valid JSON")
