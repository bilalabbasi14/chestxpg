"""Graph registry: draft graphs stored by graph_id (spec §12.4)."""

from pathlib import Path

from chestxpg.graph.models import Graph


class GraphRegistry:
    def __init__(self, root: Path) -> None:
        self.root = root

    def get(self, graph_id: str) -> Graph:
        raise NotImplementedError

    def add(self, graph: Graph) -> None:
        raise NotImplementedError

    def ids(self) -> list[str]:
        raise NotImplementedError
