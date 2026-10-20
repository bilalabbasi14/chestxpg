"""B5: worst-case path call count <= call cap (spec §3.4 B5, §3.2; decision 0009).

The worst case is the most expensive START->END walk in which every node is visited at most
`1 + cycle_policy.max_revisits_per_node` times, found by exhaustive DFS. It is an upper bound
for the validator, not the realised call count used for budget matching (§9.3).

Triggered checks are not branches: the executor fires every true TRIGGERS edge of an
ASSESS_REGION node and then continues at its NEXT target (§4.3; decision 0007), so a visit
of that node costs its own calls plus those of all its TRIGGERS targets (0009 amendment).
"""

from chestxpg.graph.models import (
    AssessRegionNode,
    FinalCheckNode,
    Graph,
    Node,
    NodeType,
    ProbeNode,
)
from chestxpg.validation import _rules as r
from chestxpg.validation._paths import Topology
from chestxpg.validation.result import CheckFailure, CheckId

# Start of B5's message for an unresolved placeholder cap (decision 0012: the seed's only
# failure until P0); the reviewer API labels such a failure "placeholder_cap".
PLACEHOLDER_CAP_MESSAGE = "call cap is the placeholder"


class WalkLimitExceeded(Exception):
    pass


def node_calls(node: Node, *, has_option_edge: bool) -> int:
    """Worst-case model calls for one visit of `node`. A DECIDE node without an `OPTION` edge
    only ever proceeds, so it makes no guidance or controller call (§4.3; 0009 amendment)."""
    if node.type is NodeType.DECIDE and not has_option_edge:
        return 0
    if isinstance(node, AssessRegionNode):
        return node.max_calls
    if isinstance(node, ProbeNode):
        return node.k
    if isinstance(node, FinalCheckNode):
        match = r.FINAL_CHECK_VARIANT.fullmatch(node.variant)
        if match is None:
            return max(r.FINAL_CHECK_CALLS.values())
        return r.FINAL_CHECK_CALLS[match.group(1)]
    return r.FIXED_CALLS[node.type]


def node_costs(graph: Graph, topo: Topology) -> dict[str, int]:
    """`node_calls` for every node, with each node's `OPTION` edges taken from `graph`."""
    option_sources = {e.source for e in graph.edges if e.relation == r.OPTION}
    return {
        node_id: node_calls(node, has_option_edge=node_id in option_sources)
        for node_id, node in topo.nodes.items()
    }


def walk_model(graph: Graph, topo: Topology) -> tuple[dict[str, list[str]], dict[str, int]]:
    """Successors and per-visit costs for the worst-case walk: TRIGGERS edges leaving an
    ASSESS_REGION node are folded into that node's cost and are not walk edges."""
    cost = node_costs(graph, topo)
    succ = {node_id: list(targets) for node_id, targets in topo.succ.items()}
    for edge in graph.edges:
        if (
            edge.relation == r.TRIGGERS
            and edge.source in topo.nodes
            and edge.target in topo.nodes
            and topo.nodes[edge.source].type is NodeType.ASSESS_REGION
        ):
            cost[edge.source] += cost[edge.target]
            succ[edge.source].remove(edge.target)
    return succ, cost


def worst_case_calls(
    topo: Topology, succ: dict[str, list[str]], cost: dict[str, int], max_visits: int
) -> int | None:
    """Most expensive START->END walk over `succ` with at most `max_visits` visits per node,
    or None if END is unreachable. Raises `WalkLimitExceeded` after `MAX_WALKS` explored
    walk prefixes."""
    limit = r.MAX_WALKS
    best: int | None = None
    explored = 0
    start_visits = {node_id: 0 for node_id in topo.nodes}
    start_visits[topo.start] = 1
    stack: list[tuple[str, int, dict[str, int]]] = [(topo.start, cost[topo.start], start_visits)]
    while stack:
        explored += 1
        if explored > limit:
            raise WalkLimitExceeded
        node_id, total, visits = stack.pop()
        if node_id == topo.end:
            best = total if best is None else max(best, total)
            continue
        for nxt in succ[node_id]:
            if visits[nxt] < max_visits:
                next_visits = dict(visits)
                next_visits[nxt] += 1
                stack.append((nxt, total + cost[nxt], next_visits))
    return best


def check_b5(graph: Graph, topo: Topology, *, paths_available: bool) -> list[CheckFailure]:
    """Worst-case calls <= `budget.max_calls`. An unresolved placeholder cap is a failure,
    never a guess. The reserve for guaranteed steps is the executor's (§5.2), not B5's."""
    out: list[CheckFailure] = []
    cap = graph.budget.max_calls
    worst: int | None = None
    if paths_available:
        max_visits = 1 + graph.cycle_policy.max_revisits_per_node
        try:
            worst = worst_case_calls(topo, *walk_model(graph, topo), max_visits)
        except WalkLimitExceeded:
            out.append(
                CheckFailure(
                    check=CheckId.B5,
                    message=f"worst case not computable within {r.MAX_WALKS} walks; "
                    "simplify the graph",
                )
            )
    if not isinstance(cap, int):
        known = "" if worst is None else f" (worst case {worst} calls)"
        out.append(
            CheckFailure(check=CheckId.B5, message=f"{PLACEHOLDER_CAP_MESSAGE} {cap!r}{known}")
        )
    elif worst is not None and worst > cap:
        out.append(
            CheckFailure(
                check=CheckId.B5, message=f"worst-case path needs {worst} calls; cap is {cap}"
            )
        )
    return out


def graph_worst_case_calls(graph: Graph) -> int | None:
    """B5's worst-case call count for `graph` (the same walk and cost table), or None when it
    cannot be computed: no well-formed topology, END unreachable, or the walk limit. A bound
    for the validator, not a realised count (§9.3)."""
    topo = Topology.of(graph)
    if not topo.well_formed:
        return None
    try:
        return worst_case_calls(
            topo, *walk_model(graph, topo), 1 + graph.cycle_policy.max_revisits_per_node
        )
    except WalkLimitExceeded:
        return None
