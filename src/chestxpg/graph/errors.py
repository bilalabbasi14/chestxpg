"""Errors of graph files and the graph registry (decision 0008)."""


class GraphError(ValueError):
    """Base class; `code` names the problem (e.g. `duplicate_key`, `hash_mismatch`)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class GraphFileError(GraphError):
    """A graph file that cannot be loaded or saved, or an unsafe graph_id."""


class RegistryError(GraphError):
    """A registry operation that was refused (e.g. `graph_id_conflict`, `hash_mismatch`)."""
