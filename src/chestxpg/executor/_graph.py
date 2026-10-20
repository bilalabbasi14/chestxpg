"""Read-only view of a graph for the control loop: nodes, out-edges in file order, parsed
conditions, and the DECIDE continuation (decision 0007)."""

from dataclasses import dataclass

from chestxpg.conditions import Condition, ConditionError, parse
from chestxpg.executor.interface import ExecutorError, GraphNotRunnableError
from chestxpg.graph.models import Edge, Graph, Node, NodeType
from chestxpg.validation import (
    NEXT,
    OPTION,
    OPTIONAL_TYPES,
    TRIGGERS,
    worst_case_node_calls,
)
from chestxpg.vocab.vocabulary import Vocabulary

# DRAFT(spec§3.1): the invariant-guaranteed steps the reserve protects: the nodes I1-I4
# require on every path (§3.2 "Protected by"). QUALITY_CHECK and optional nodes are not.
GUARANTEED_TYPES = frozenset(
    {
        NodeType.ASSESS_REGION,
        NodeType.VERIFY_EVIDENCE,
        NodeType.GENERATE_REPORT,
        NodeType.FINAL_CHECK,
    }
)


@dataclass(frozen=True)
class GraphView:
    graph: Graph
    nodes: dict[str, Node]
    out: dict[str, list[Edge]]
    conditions: dict[tuple[str, str], Condition]
    start: str
    max_visits: int
    cost: dict[str, int]  # worst-case calls per visit (decision 0009 table and amendment)
    reserve: dict[str, int]  # guaranteed calls from this node (inclusive) to END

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
        cost = {
            node_id: worst_case_node_calls(
                node, has_option_edge=any(e.relation == OPTION for e in out[node_id])
            )
            for node_id, node in nodes.items()
        }
        return cls(
            graph=graph,
            nodes=nodes,
            out=out,
            conditions=conditions,
            start=starts[0],
            max_visits=1 + graph.cycle_policy.max_revisits_per_node,
            cost=cost,
            reserve=_reserves(nodes, out, cost),
        )

    def is_optional(self, node_id: str) -> bool:
        return self.nodes[node_id].type in OPTIONAL_TYPES

    def triggers(self, node_id: str) -> list[Edge]:
        """TRIGGERS edges out of `node_id`, in file order (Q2: every true one fires)."""
        return [e for e in self.out[node_id] if e.relation == TRIGGERS]

    def next_target(self, node_id: str) -> str:
        """The single unconditional successor of a non-DECIDE node."""
        nexts = [e for e in self.out[node_id] if e.relation == NEXT]
        if len(nexts) != 1:
            raise ExecutorError(f"node {node_id} needs exactly one NEXT edge, has {len(nexts)}")
        return nexts[0].target

    def options(self, decide_id: str) -> list[Edge]:
        """A DECIDE node's advised optional actions: its OPTION edges, in file order (B1:
        they lead only to optional nodes)."""
        return [e for e in self.out[decide_id] if e.relation == OPTION]

    def continuation(self, decide_id: str) -> str:
        """Where `proceed` goes: the DECIDE node's one NEXT edge (decision 0009 amendment)."""
        return self.next_target(decide_id)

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


def _reserves(
    nodes: dict[str, Node], out: dict[str, list[Edge]], cost: dict[str, int]
) -> dict[str, int]:
    """Q1: for each node, the worst case (most expensive simple path to END) of the calls of
    the invariant-guaranteed nodes from that node on, itself included. Graphs are small
    (~10-25 nodes) and cycles run only through optional, DECIDE and RECORD nodes (B4)."""

    def best(node_id: str, visiting: frozenset[str]) -> int:
        own = cost[node_id] if nodes[node_id].type in GUARANTEED_TYPES else 0
        ahead = [
            best(e.target, visiting | {node_id}) for e in out[node_id] if e.target not in visiting
        ]
        return own + max(ahead, default=0)

    return {node_id: best(node_id, frozenset()) for node_id in nodes}


def reserve_at_start(graph: Graph, vocabulary: Vocabulary) -> int | None:
    """The reserve for invariant-guaranteed steps at START (Q1, decision 0007): the calls
    held back from optional checks when a study begins. None for a graph the executor
    refuses to run (`GraphNotRunnableError`)."""
    try:
        view = GraphView.build(graph, vocabulary)
    except GraphNotRunnableError:
        return None
    return view.reserve[view.start]
