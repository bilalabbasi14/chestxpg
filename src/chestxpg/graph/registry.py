"""Graph registry: canonical graph files plus a deterministic index (spec §6 step 1, §7.1,
§7.6, §12.3, §12.4; decision 0008).

Layout of `root`:
- `<graph_id>.json`: the graph's canonical serialisation (`io.canonical_json`);
- `_index.json`: `{"registry_format": 1, "graphs": [...]}`, one row per graph sorted by
  `graph_id`, in the same canonical JSON encoding, so git diffs stay small.

The index is read on every call (no cache; one writer at a time). Every write is atomic.
The registry never runs git: committing the directory stays manual (§12.3). Rejected edit
sets never reach it (§7.6); only registered graphs exist here.
"""

import hashlib
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from chestxpg.graph.errors import GraphFileError, RegistryError
from chestxpg.graph.io import (
    canonical_bytes,
    canonical_json,
    check_graph_id,
    graph_sha256,
    load_graph,
    read_strict_json,
    save_graph,
    write_atomic,
)
from chestxpg.graph.models import Graph, Sha256Hex

INDEX_FILE = "_index.json"  # `_` cannot start a graph_id, so no graph file collides
REGISTRY_FORMAT = 1
# The repository's registry directory; GraphRegistry takes `root` explicitly so that no
# caller writes to it by accident.
DEFAULT_REGISTRY_DIR = Path("graphs")


class GraphStatus(StrEnum):
    # DRAFT(spec§6): status values. draft = registered; frozen = §6 step 1 done (hash
    # recorded, vocabulary hash present, runnable budget). No `rejected`: rejected edit
    # sets never enter the registry (§7.6).
    DRAFT = "draft"
    FROZEN = "frozen"


class RegistryEntry(BaseModel):
    """One index row. Status lives only here, so freezing never changes a graph's hash."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    graph_id: str
    parent_id: str | None
    sha256: Sha256Hex
    vocabulary_version: str
    vocabulary_sha256: Sha256Hex | None
    status: GraphStatus


class _Index(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registry_format: Literal[1]
    graphs: list[RegistryEntry]


class GraphRegistry:
    def __init__(self, root: Path) -> None:
        self.root = root

    # -- reading -------------------------------------------------------------------

    def ids(self) -> list[str]:
        """Registered graph IDs, sorted."""
        return sorted(self._read_index())

    def entry(self, graph_id: str) -> RegistryEntry:
        """The index row for `graph_id`; `not_registered` if absent."""
        return self._entry(self._read_index(), graph_id)

    def get(self, graph_id: str) -> Graph:
        """The registered graph, after `verify`; a tampered file raises `hash_mismatch`."""
        path = self._path(graph_id)
        if not self.verify(graph_id):
            raise RegistryError("hash_mismatch", f"{path.name} does not match its index entry")
        return load_graph(path)

    def verify(self, graph_id: str) -> bool:
        """True if the file exists, its bytes hash to the index entry's sha256, and the graph
        inside carries this graph_id. Any edit to the file, even whitespace, makes it False."""
        entry = self.entry(graph_id)
        path = self._path(graph_id)
        if not path.is_file():
            return False
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry.sha256:
            return False
        try:
            return load_graph(path).graph_id == graph_id
        except GraphFileError:
            return False

    def lineage(self, graph_id: str) -> list[str]:
        """`[graph_id, parent, ..., seed]`. A loop in a tampered index raises `lineage_cycle`."""
        entries = self._read_index()
        self._entry(entries, graph_id)
        chain: list[str] = []
        current: str | None = graph_id
        while current is not None:
            if current in chain:
                raise RegistryError("lineage_cycle", f"parent chain loops: {[*chain, current]}")
            if current not in entries:
                raise RegistryError("index_invalid", f"parent {current!r} is not in the index")
            chain.append(current)
            current = entries[current].parent_id
        return chain

    # -- writing -------------------------------------------------------------------

    def register(self, graph: Graph) -> RegistryEntry:
        """Store `graph` as a draft and return its index row.

        Re-registering identical content is a no-op (after checking the stored file has not
        been tampered with). Refuses: a different graph under a registered ID or over an
        unindexed file (`graph_id_conflict`); an unregistered parent (`parent_missing`); an
        unsafe ID (`graph_id_unsafe`).
        """
        path = self._path(graph.graph_id)
        entries = self._read_index()
        sha = graph_sha256(graph)

        existing = entries.get(graph.graph_id)
        if existing is not None:
            if existing.sha256 != sha:
                raise RegistryError(
                    "graph_id_conflict", f"{graph.graph_id!r} is registered with other content"
                )
            if not self.verify(graph.graph_id):
                raise RegistryError("hash_mismatch", f"{path.name} does not match its index entry")
            return existing

        if graph.parent_id is not None and graph.parent_id not in entries:
            raise RegistryError("parent_missing", f"parent {graph.parent_id!r} is not registered")

        if path.exists():  # left by an interrupted register(): adopt only identical content
            if path.read_bytes() != canonical_json(graph):
                raise RegistryError(
                    "graph_id_conflict", f"{path.name} exists, unindexed, with other content"
                )
        else:
            self.root.mkdir(parents=True, exist_ok=True)
            save_graph(graph, path)

        entry = RegistryEntry(
            graph_id=graph.graph_id,
            parent_id=graph.parent_id,
            sha256=sha,
            vocabulary_version=graph.vocabulary_version,
            vocabulary_sha256=graph.vocabulary_sha256,
            status=GraphStatus.DRAFT,
        )
        self._write_index({**entries, graph.graph_id: entry})
        return entry

    def add(self, graph: Graph) -> None:
        """Phase 0 signature; same as `register`."""
        self.register(graph)

    def freeze(self, graph_id: str) -> RegistryEntry:
        """Mark a registered graph `frozen` (spec §6 step 1). Irreversible; freezing a frozen
        graph is a no-op.

        Verifies the file hash first (`hash_mismatch`), then refuses a graph without
        `vocabulary_sha256` (`vocabulary_hash_missing`) or with a placeholder budget
        (`budget_unresolved`): a frozen graph must be runnable. Only the index changes, so
        the graph's hash stays the same.

        Does NOT run the validator: `graph` cannot import `validation` (which imports
        `graph`). The caller must run `validation.validate()` and get a clean result before
        freezing. Comparing `vocabulary_sha256` with the vocabulary file is B9's job.
        """
        entries = self._read_index()
        entry = self._entry(entries, graph_id)
        if not self.verify(graph_id):
            raise RegistryError("hash_mismatch", f"{graph_id}.json does not match its index entry")
        if entry.status is GraphStatus.FROZEN:
            return entry

        graph = load_graph(self._path(graph_id))
        if graph.vocabulary_sha256 is None:
            raise RegistryError(
                "vocabulary_hash_missing", f"{graph_id!r} has no vocabulary_sha256 recorded"
            )
        budget = graph.budget
        if not isinstance(budget.max_calls, int) or not isinstance(
            budget.reserved_for_guaranteed, int
        ):
            raise RegistryError(
                "budget_unresolved",
                f"{graph_id!r} budget still holds a placeholder: "
                f"max_calls={budget.max_calls!r}, "
                f"reserved_for_guaranteed={budget.reserved_for_guaranteed!r}",
            )

        frozen = RegistryEntry.model_validate({**entry.model_dump(), "status": GraphStatus.FROZEN})
        self._write_index({**entries, graph_id: frozen})
        return frozen

    # -- internals -----------------------------------------------------------------

    def _path(self, graph_id: str) -> Path:
        check_graph_id(graph_id)
        return self.root / f"{graph_id}.json"

    def _entry(self, entries: dict[str, RegistryEntry], graph_id: str) -> RegistryEntry:
        check_graph_id(graph_id)
        if graph_id not in entries:
            raise RegistryError("not_registered", f"{graph_id!r} is not registered")
        return entries[graph_id]

    def _read_index(self) -> dict[str, RegistryEntry]:
        path = self.root / INDEX_FILE
        if not path.exists():
            return {}

        def invalid(code: str, message: str) -> RegistryError:
            return RegistryError("index_invalid", f"{code}: {message}")

        data = read_strict_json(path, invalid)
        try:
            index = _Index.model_validate(data)
        except ValidationError as e:
            raise RegistryError("index_invalid", f"{INDEX_FILE}: {e}") from None
        entries: dict[str, RegistryEntry] = {}
        for row in index.graphs:
            try:
                check_graph_id(row.graph_id)
            except GraphFileError as e:
                raise RegistryError("index_invalid", e.message) from None
            if row.graph_id in entries:
                raise RegistryError("index_invalid", f"{row.graph_id!r} listed twice")
            entries[row.graph_id] = row
        return entries

    def _write_index(self, entries: dict[str, RegistryEntry]) -> None:
        rows = [entries[graph_id].model_dump(mode="json") for graph_id in sorted(entries)]
        data = {"registry_format": REGISTRY_FORMAT, "graphs": rows}
        self.root.mkdir(parents=True, exist_ok=True)
        write_atomic(self.root / INDEX_FILE, canonical_bytes(data))
