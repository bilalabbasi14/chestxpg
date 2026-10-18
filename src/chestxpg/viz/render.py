"""Graph rendering (spec §14 M3: graph visualisation)."""

from typing import Literal

from chestxpg.graph.models import Graph


def render(graph: Graph, fmt: Literal["mermaid", "markdown"] = "mermaid") -> str:
    raise NotImplementedError
