"""Graph topology for the validator: own iterative DFS, no networkx (decision 0009).

Graphs are small (about 10-25 nodes, spec §3.4 implementation note), so reachability is
computed per node and paths are enumerated explicitly.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field

from chestxpg.graph.models import Graph, Node, NodeType


@dataclass
class Topology:
    """Nodes by ID and adjacency built from the graph's edges (edge order kept)."""

    nodes: dict[str, Node]
    succ: dict[str, list[str]]
    pred: dict[str, list[str]]
    duplicate_ids: list[str] = field(default_factory=list)
    dangling: list[tuple[int, str]] = field(default_factory=list)  # (edge index, missing id)
    starts: list[str] = field(default_factory=list)
    ends: list[str] = field(default_factory=list)

    @classmethod
    def of(cls, graph: Graph) -> "Topology":
        nodes: dict[str, Node] = {}
        duplicates: list[str] = []
        for node in graph.nodes:
            if node.id in nodes:
                duplicates.append(node.id)
            nodes[node.id] = node
        succ: dict[str, list[str]] = {node_id: [] for node_id in nodes}
        pred: dict[str, list[str]] = {node_id: [] for node_id in nodes}
        dangling: list[tuple[int, str]] = []
        for index, edge in enumerate(graph.edges):
            missing = [end for end in (edge.source, edge.target) if end not in nodes]
            dangling += [(index, end) for end in missing]
            if not missing:
                succ[edge.source].append(edge.target)
                pred[edge.target].append(edge.source)
        return cls(
            nodes=nodes,
            succ=succ,
            pred=pred,
            duplicate_ids=duplicates,
            dangling=dangling,
            starts=[n.id for n in graph.nodes if n.type is NodeType.START],
            ends=[n.id for n in graph.nodes if n.type is NodeType.END],
        )

    @property
    def well_formed(self) -> bool:
        """One START, one END, unique node IDs and no dangling edge: path checks can run."""
        return (
            len(self.starts) == 1
            and len(self.ends) == 1
            and not self.duplicate_ids
            and not self.dangling
        )

    @property
    def start(self) -> str:
        return self.starts[0]

    @property
    def end(self) -> str:
        return self.ends[0]

    def reachable(self, origin: str, *, reverse: bool = False) -> set[str]:
        """Nodes reachable from `origin` (or reaching it, with `reverse`), origin included."""
        adjacency = self.pred if reverse else self.succ
        seen = {origin}
        stack = [origin]
        while stack:
            for nxt in adjacency[stack.pop()]:
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen

    def simple_paths(self) -> Iterator[list[str]]:
        """Every START->END path that visits no node twice (iterative DFS)."""
        stack: list[tuple[str, list[str]]] = [(self.start, [self.start])]
        while stack:
            node, path = stack.pop()
            if node == self.end:
                yield path
                continue
            for nxt in reversed(self.succ[node]):
                if nxt not in path:
                    stack.append((nxt, [*path, nxt]))

    def cyclic_groups(self, members: set[str] | None = None) -> list[set[str]]:
        """Strongly connected groups that contain a cycle, within `members` (default: all).

        Graphs are small, so groups are found from per-node reachability.
        """
        scope = set(self.nodes) if members is None else members
        reach = {n: self._reach_within(n, scope) for n in scope}
        groups: list[set[str]] = []
        assigned: set[str] = set()
        for node in self.nodes:
            if node not in scope or node in assigned:
                continue
            group = {other for other in reach[node] if node in reach[other]}
            assigned |= group
            if len(group) > 1 or node in self.succ[node]:
                groups.append(group)
        return groups

    def _reach_within(self, origin: str, scope: set[str]) -> set[str]:
        seen = {origin}
        stack = [origin]
        while stack:
            for nxt in self.succ[stack.pop()]:
                if nxt in scope and nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen
