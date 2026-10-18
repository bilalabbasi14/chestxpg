"""Graph load/save (spec §3.1)."""

from pathlib import Path

from chestxpg.graph.models import Graph


def load_graph(path: Path) -> Graph:
    raise NotImplementedError


def save_graph(graph: Graph, path: Path) -> None:
    raise NotImplementedError
