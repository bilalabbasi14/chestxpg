"""Guaranteed-function invariants I1-I4 by explicit path enumeration (spec §3.4 A; decision
0009).

"Path" means a simple START->END path (no node twice). Checking simple paths suffices for
"every path passes X": any walk contains a simple path with a subset of its nodes. Ordering
(I2, I4) is checked on the same paths; cycles through mandatory nodes, which could reorder
them, are rejected by B4.
"""

from collections.abc import Iterable

from chestxpg.graph.models import (
    AssessRegionNode,
    FinalCheckNode,
    GenerateReportNode,
    Graph,
    NodeType,
)
from chestxpg.validation import _rules as r
from chestxpg.validation._paths import Topology
from chestxpg.validation.result import CheckFailure, CheckId, edge_location, node_location
from chestxpg.vocab.vocabulary import Vocabulary

C = CheckId


def _show(path: list[str]) -> str:
    return " -> ".join(path)


# -- I1 ------------------------------------------------------------------------------


def check_i1_static(graph: Graph, topo: Topology, vocabulary: Vocabulary) -> list[CheckFailure]:
    """The coverage list is the vocabulary's region set (order not meaningful; §3.2), and
    every edge into an ASSESS_REGION node is unconditional."""
    out: list[CheckFailure] = []
    expected, actual = set(vocabulary.region_ids()), set(graph.coverage_list)
    if actual != expected:
        out.append(
            CheckFailure(
                check=C.I1,
                message=f"coverage_list differs from the vocabulary regions: missing "
                f"{sorted(expected - actual)}, extra {sorted(actual - expected)}",
            )
        )
    for edge in graph.edges:
        target = topo.nodes.get(edge.target)
        if target is not None and target.type is NodeType.ASSESS_REGION and edge.condition:
            out.append(
                CheckFailure(
                    check=C.I1,
                    message="edges into ASSESS_REGION must be unconditional",
                    location=edge_location(edge.source, edge.target),
                )
            )
    return out


def check_i1_paths(
    topo: Topology, paths: list[list[str]], vocabulary: Vocabulary
) -> list[CheckFailure]:
    """Every vocabulary region is covered by an ASSESS_REGION node on every path."""
    regions = vocabulary.region_ids()
    first_gap: dict[str, list[str]] = {}
    for path in paths:
        covered = {
            region
            for node_id in path
            if isinstance(node := topo.nodes[node_id], AssessRegionNode)
            for region in node.covers
        }
        for region in regions:
            if region not in covered:
                first_gap.setdefault(region, path)
    return [
        CheckFailure(check=C.I1, message=f"region {region!r} not assessed on path {_show(path)}")
        for region, path in first_gap.items()
    ]


# -- I2 ------------------------------------------------------------------------------


def check_i2(topo: Topology, paths: list[list[str]]) -> list[CheckFailure]:
    """Every path reaches GENERATE_REPORT, and passes VERIFY_EVIDENCE after its last
    ASSESS_REGION before the report (decision 0009, Q6a)."""
    problems: dict[str, list[str]] = {}
    for path in paths:
        types = [topo.nodes[n].type for n in path]
        if NodeType.GENERATE_REPORT not in types:
            problems.setdefault("no GENERATE_REPORT on path", path)
            continue
        report = types.index(NodeType.GENERATE_REPORT)
        last_assess = max(
            (i for i, t in enumerate(types[:report]) if t is NodeType.ASSESS_REGION), default=-1
        )
        if NodeType.VERIFY_EVIDENCE not in types[last_assess + 1 : report]:
            problems.setdefault(
                "no VERIFY_EVIDENCE between the last ASSESS_REGION and GENERATE_REPORT", path
            )
    return [
        CheckFailure(check=C.I2, message=f"{problem}: {_show(path)}")
        for problem, path in problems.items()
    ]


# -- I3 ------------------------------------------------------------------------------


def check_i3(graph: Graph) -> list[CheckFailure]:
    """GENERATE_REPORT reads the evidence record only: its schema has no input field. Kept
    explicit so a schema change is reported as I3; a file giving it an input fails at load
    time and `validate_file` reports that as I3."""
    if "input" in GenerateReportNode.model_fields:
        return [
            CheckFailure(
                check=C.I3,
                message="GENERATE_REPORT schema has an input field",
                location=node_location(n.id),
            )
            for n in graph.nodes
            if isinstance(n, GenerateReportNode)
        ]
    return []


# -- I4 ------------------------------------------------------------------------------


def check_i4_variants(graph: Graph) -> list[CheckFailure]:
    """Every FINAL_CHECK variant is in the whitelist, F1 alone (it keeps traceability,
    contradiction and negative provenance, §5.5; spec v0.7.3 §2.2 retires F2 and F4)."""
    return [
        CheckFailure(
            check=C.I4,
            message=f"final-check variant {n.variant!r} not in the whitelist F1",
            location=node_location(n.id),
        )
        for n in graph.nodes
        if isinstance(n, FinalCheckNode) and not r.FINAL_CHECK_VARIANT.fullmatch(n.variant)
    ]


def check_i4_paths(topo: Topology, paths: list[list[str]]) -> list[CheckFailure]:
    """Every path from GENERATE_REPORT to END passes a whitelisted FINAL_CHECK."""
    first: list[str] | None = None
    for path in paths:
        nodes = [topo.nodes[n] for n in path]
        reports = [i for i, node in enumerate(nodes) if node.type is NodeType.GENERATE_REPORT]
        if not reports:
            continue  # I2 reports a path without a report
        after = nodes[reports[0] + 1 :]
        if not any(_whitelisted(node) for node in after):
            first = first or path
    if first is None:
        return []
    return [
        CheckFailure(
            check=C.I4,
            message=f"no whitelisted FINAL_CHECK between GENERATE_REPORT and END: {_show(first)}",
        )
    ]


def check_i4_order(topo: Topology, paths: list[list[str]]) -> list[CheckFailure]:
    """On every path, every FINAL_CHECK comes after a GENERATE_REPORT: one before it has no
    report to check (decision 0009 amendment 2026-11-13). Since spec v0.7.3 W-1 there is no
    template fallback for that, so it is refused here rather than at run time. One failure
    per such node, with the first path that shows it."""
    early: dict[str, list[str]] = {}
    for path in paths:
        reported = False
        for node_id in path:
            node_type = topo.nodes[node_id].type
            if node_type is NodeType.GENERATE_REPORT:
                reported = True
            elif node_type is NodeType.FINAL_CHECK and not reported:
                early.setdefault(node_id, path)
    return [
        CheckFailure(
            check=C.I4,
            message=f"FINAL_CHECK {node_id!r} before any GENERATE_REPORT: {_show(path)}",
            location=node_location(node_id),
        )
        for node_id, path in early.items()
    ]


def _whitelisted(node: object) -> bool:
    return isinstance(node, FinalCheckNode) and bool(r.FINAL_CHECK_VARIANT.fullmatch(node.variant))


def path_checks(topo: Topology, vocabulary: Vocabulary) -> Iterable[CheckFailure]:
    """I1 (paths), I2 and I4 (paths: a whitelisted FINAL_CHECK after the report, and no
    FINAL_CHECK before it) over every simple START->END path."""
    paths = list(topo.simple_paths())
    yield from check_i1_paths(topo, paths, vocabulary)
    yield from check_i2(topo, paths)
    yield from check_i4_paths(topo, paths)
    yield from check_i4_order(topo, paths)
