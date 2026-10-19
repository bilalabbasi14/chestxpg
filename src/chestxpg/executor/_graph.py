"""Read-only view of a graph for the control loop: nodes, out-edges in file order, parsed
conditions, and the DECIDE continuation (decision 0007)."""

from dataclasses import dataclass

from chestxpg.conditions import Condition, ConditionError, parse
from chestxpg.executor.interface import ExecutorError, GraphNotRunnableError
from chestxpg.graph.models import Edge, Graph, Node, NodeType
from chestxpg.validation import NEXT, OPTION, OPTIONAL_TYPES, TRIGGERS
from chestxpg.vocab.vocabulary import Vocabulary

PROCEED = "proceed"  # the DECIDE action that always exists (§4.3)


@dataclass(frozen=True)
class GraphView:
    graph: Graph
    nodes: dict[str, Node]
    out: dict[str, list[Edge]]
    conditions: dict[tuple[str, str], Condition]
    start: str
    max_visits: int

    @classmethod
    def build(cls, graph: Graph, vocabulary: Vocabulary) -> "GraphView":
        nodes = {n.id: n for n in graph.nodes}
        starts = [n.id for n in graph.nodes if n.type is NodeType.START]
        if len(starts) != 1 or len(nodes) != len(graph.nodes):
            raise GraphNotRunnableError("graph needs exactly one START and unique node IDs")
        out: dict[str, list[Edge]] = {node_id: [] for node_id in nodes}
        conditions: dict[tuple[str, str], Condition] = {}
        for edge in graph.edges:
            if edge.source not in nodes or edge.target not in nodes:
                raise GraphNotRunnableError(f"edge {edge.source}->{edge.target}: unknown node")
            out[edge.source].append(edge)
            if edge.condition:
                try:
                    conditions[(edge.source, edge.target)] = parse(edge.condition, vocabulary)
                except ConditionError as e:
                    raise GraphNotRunnableError(
                        f"edge {edge.source}->{edge.target}: condition does not parse: {e}"
                    ) from e
        return cls(
            graph=graph,
            nodes=nodes,
            out=out,
            conditions=conditions,
            start=starts[0],
            max_visits=1 + graph.cycle_policy.max_revisits_per_node,
        )

    def is_optional(self, node_id: str) -> bool:
        return self.nodes[node_id].type in OPTIONAL_TYPES

    def triggers(self, node_id: str) -> list[Edge]:
        """TRIGGERS edges out of `node_id`, in file order (Q2: first true one fires)."""
        return [e for e in self.out[node_id] if e.relation == TRIGGERS]

    def next_target(self, node_id: str) -> str:
        """The single unconditional successor of a non-DECIDE node."""
        nexts = [e for e in self.out[node_id] if e.relation == NEXT]
        if len(nexts) != 1:
            raise ExecutorError(f"node {node_id} needs exactly one NEXT edge, has {len(nexts)}")
        return nexts[0].target

    def options(self, decide_id: str) -> list[Edge]:
        """A DECIDE node's optional actions: OPTION edges to optional nodes, file order."""
        return [
            e for e in self.out[decide_id] if e.relation == OPTION and self.is_optional(e.target)
        ]

    def continuation(self, decide_id: str) -> str:
        """Where `proceed` goes: the one out-edge of a DECIDE node to a non-optional node
        (0009 writes it as OPTION or NEXT; decision 0007 Q6)."""
        targets = [
            e.target
            for e in self.out[decide_id]
            if e.relation in (NEXT, OPTION) and not self.is_optional(e.target)
        ]
        if len(targets) != 1:
            raise ExecutorError(
                f"DECIDE {decide_id} needs exactly one continuation, has {len(targets)}"
            )
        return targets[0]

    def subgraph_hops(self, node_id: str, hops: int = 2) -> list[list[str]]:
        """Edge text of the local subgraph, grouped by hop from `node_id`, without relation
        labels (§4.3; PG §C3). Only edges carrying guidance or pitfalls contribute text."""
        # DRAFT(spec§4.3): serialisation "<source> -> <target>: <guidance> <pitfalls>",
        # outgoing hops only.
        grouped: list[list[str]] = []
        frontier = [node_id]
        seen = {node_id}
        for _ in range(hops):
            texts: list[str] = []
            nxt: list[str] = []
            for source in frontier:
                for edge in self.out[source]:
                    text = " ".join(t for t in (edge.guidance, edge.pitfalls) if t)
                    if text:
                        texts.append(f"{edge.source} -> {edge.target}: {text}")
                    if edge.target not in seen:
                        seen.add(edge.target)
                        nxt.append(edge.target)
            grouped.append(texts)
            frontier = nxt
        return grouped
