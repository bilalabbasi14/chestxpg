"""Structural checks B1-B4, B6, B7, B9 (spec §3.4 B; decision 0009)."""

import ast
import re
from collections.abc import Set

from chestxpg.conditions import ConditionError, parse
from chestxpg.enums import ConceptStatus
from chestxpg.graph.models import (
    AssessRegionNode,
    Edge,
    Graph,
    NodeType,
    ProbeNode,
    SecondReadNode,
    VerifyEvidenceNode,
    ZoomNode,
)
from chestxpg.validation import _rules as r
from chestxpg.validation._paths import Topology
from chestxpg.validation.result import CheckFailure, CheckId, edge_location, node_location
from chestxpg.vocab.errors import VocabularyError
from chestxpg.vocab.vocabulary import Vocabulary

C = CheckId

# An all-caps token standing alone in edge text (B9 scans these for concept IDs).
_CAPS_TOKEN = re.compile(r"(?<![A-Za-z0-9_])[A-Z][A-Z0-9_]*(?![A-Za-z0-9_])")
# Concepts a condition or edge text may name: active ones, and OTHER (decision 0006).
_NAMEABLE_STATUSES = frozenset({ConceptStatus.ACTIVE, ConceptStatus.OTHER})


def _edge_loc(edge: Edge) -> str:
    return edge_location(edge.source, edge.target)


# -- B1 ------------------------------------------------------------------------------


def check_b1(graph: Graph, topo: Topology) -> list[CheckFailure]:
    """Identifiers from fixed sets: relations (with their rules and one NEXT edge per node),
    operations, inputs, crops, probe k and verifier variants; ASSESS_REGION `max_calls`
    (V7-3). Node types are fixed by the schema; template IDs are B7; final-check variants
    are I4."""
    out: list[CheckFailure] = []
    for edge in graph.edges:
        loc = _edge_loc(edge)
        if edge.relation not in r.RELATIONS:
            out.append(
                CheckFailure(
                    check=C.B1, message=f"unknown relation {edge.relation!r}", location=loc
                )
            )
            continue
        source = topo.nodes.get(edge.source)
        target = topo.nodes.get(edge.target)
        into_assess = target is not None and target.type is NodeType.ASSESS_REGION
        # a condition on an edge into ASSESS_REGION is I1's unconditional-edge rule (§4.4)
        if edge.relation == r.NEXT and edge.condition is not None and not into_assess:
            out.append(
                CheckFailure(check=C.B1, message="NEXT edges are unconditional", location=loc)
            )
        if (
            edge.relation in (r.OPTION, r.TRIGGERS)
            and target is not None
            and target.type not in r.OPTIONAL_TYPES
        ):
            out.append(
                CheckFailure(
                    check=C.B1,
                    message=f"{edge.relation} must lead to an optional node "
                    f"(ZOOM, SECOND_READ, PROBE), not {target.type.value}",
                    location=loc,
                )
            )
        if edge.relation == r.TRIGGERS:
            if edge.condition is None:
                out.append(
                    CheckFailure(check=C.B1, message="TRIGGERS needs a condition", location=loc)
                )
            if source is not None and source.type is not NodeType.ASSESS_REGION:
                out.append(
                    CheckFailure(
                        check=C.B1,
                        message="TRIGGERS must leave an ASSESS_REGION node",
                        location=loc,
                    )
                )
        if edge.relation == r.OPTION and source is not None and source.type is not NodeType.DECIDE:
            out.append(
                CheckFailure(check=C.B1, message="OPTION must leave a DECIDE node", location=loc)
            )
    out += _next_edge_rules(graph, topo)

    for node in graph.nodes:
        loc = node_location(node.id)
        if isinstance(node, AssessRegionNode):
            if node.operation not in r.OPERATIONS:
                out.append(
                    CheckFailure(
                        check=C.B1, message=f"unknown operation {node.operation!r}", location=loc
                    )
                )
            if node.input not in r.INPUT_CROP_SIDES:
                out.append(
                    CheckFailure(check=C.B1, message=f"unknown input {node.input!r}", location=loc)
                )
            if node.max_calls != r.ASSESS_MAX_CALLS:
                out.append(
                    CheckFailure(
                        check=C.B1,
                        message=f"ASSESS_REGION max_calls={node.max_calls}, must be "
                        f"{r.ASSESS_MAX_CALLS} (one call and one stricter retry)",
                        location=loc,
                    )
                )
        elif isinstance(node, ZoomNode) and node.crop not in r.CROP_NAMES:
            out.append(
                CheckFailure(check=C.B1, message=f"unknown crop {node.crop!r}", location=loc)
            )
        elif isinstance(node, ProbeNode) and node.k not in r.PROBE_K:
            out.append(
                CheckFailure(
                    check=C.B1, message=f"probe k={node.k} not in {sorted(r.PROBE_K)}", location=loc
                )
            )
        elif isinstance(node, VerifyEvidenceNode) and not r.VERIFY_VARIANT.fullmatch(node.variant):
            out.append(
                CheckFailure(
                    check=C.B1, message=f"unknown verifier variant {node.variant!r}", location=loc
                )
            )
    return out


def _next_targets(graph: Graph, node_id: str) -> list[str]:
    return [e.target for e in graph.edges if e.source == node_id and e.relation == r.NEXT]


def _next_edge_rules(graph: Graph, topo: Topology) -> list[CheckFailure]:
    """V7-3: every node except END has exactly one NEXT edge, the step the executor takes
    next (for DECIDE, its `proceed`; decision 0009 amendment). A triggered check is a side
    trip, so its target's only out-edge is NEXT back to where the triggering ASSESS_REGION
    node continues."""
    out: list[CheckFailure] = []
    for node in graph.nodes:
        if node.type is NodeType.END:
            continue
        nexts = _next_targets(graph, node.id)
        if len(nexts) != 1:
            role = " (proceed)" if node.type is NodeType.DECIDE else ""
            out.append(
                CheckFailure(
                    check=C.B1,
                    message=f"{node.type.value} needs exactly one NEXT edge{role}, "
                    f"has {len(nexts)}",
                    location=node_location(node.id),
                )
            )
    for edge in graph.edges:
        if edge.relation != r.TRIGGERS or edge.target not in topo.nodes:
            continue
        continues_at = _next_targets(graph, edge.source)
        target_out = [(e.relation, e.target) for e in graph.edges if e.source == edge.target]
        if len(continues_at) != 1 or target_out != [(r.NEXT, continues_at[0])]:
            out.append(
                CheckFailure(
                    check=C.B1,
                    message="a triggered node must return by one NEXT edge to the triggering "
                    f"node's NEXT target {continues_at}",
                    location=_edge_loc(edge),
                )
            )
    return out


# -- B2 ------------------------------------------------------------------------------


def check_b2(graph: Graph, topo: Topology) -> list[CheckFailure]:
    """Endpoints exist, one START and one END, every node reachable from START and reaching END."""
    out: list[CheckFailure] = []
    for node_id in topo.duplicate_ids:
        out.append(
            CheckFailure(
                check=C.B2,
                message=f"node ID {node_id!r} used twice",
                location=node_location(node_id),
            )
        )
    for kind, found in (("START", topo.starts), ("END", topo.ends)):
        if len(found) != 1:
            out.append(
                CheckFailure(check=C.B2, message=f"expected one {kind} node, found {len(found)}")
            )
    for index, missing in topo.dangling:
        out.append(
            CheckFailure(
                check=C.B2,
                message=f"edge endpoint {missing!r} does not exist",
                location=_edge_loc(graph.edges[index]),
            )
        )
    if len(topo.starts) == 1 and len(topo.ends) == 1:
        from_start = topo.reachable(topo.start)
        to_end = topo.reachable(topo.end, reverse=True)
        for node_id in topo.nodes:
            if node_id not in from_start:
                out.append(
                    CheckFailure(
                        check=C.B2,
                        message="not reachable from START",
                        location=node_location(node_id),
                    )
                )
            elif node_id not in to_end:
                out.append(
                    CheckFailure(
                        check=C.B2, message="has no path to END", location=node_location(node_id)
                    )
                )
    return out


# -- B3 ------------------------------------------------------------------------------


def check_b3(graph: Graph, topo: Topology) -> list[CheckFailure]:
    """Optional nodes (ZOOM, SECOND_READ, PROBE) only on edges leaving ASSESS_REGION or DECIDE."""
    out: list[CheckFailure] = []
    for edge in graph.edges:
        source, target = topo.nodes.get(edge.source), topo.nodes.get(edge.target)
        if source is None or target is None or target.type not in r.OPTIONAL_TYPES:
            continue
        if source.type not in r.OPTIONAL_PREDECESSOR_TYPES:
            out.append(
                CheckFailure(
                    check=C.B3,
                    message=f"{target.type.value} reached from {source.type.value}; optional nodes "
                    "only follow ASSESS_REGION or DECIDE",
                    location=_edge_loc(edge),
                )
            )
    return out


# -- B4 ------------------------------------------------------------------------------


def check_b4(graph: Graph, topo: Topology) -> list[CheckFailure]:
    """Cycles only through optional nodes (anchored at DECIDE/RECORD); revisits <= 1."""
    out: list[CheckFailure] = []
    policy = graph.cycle_policy
    if policy.max_revisits_per_node > r.MAX_REVISITS_PER_NODE:
        out.append(
            CheckFailure(
                check=C.B4,
                message=f"max_revisits_per_node={policy.max_revisits_per_node} exceeds "
                f"{r.MAX_REVISITS_PER_NODE}",
            )
        )
    groups = topo.cyclic_groups()
    if groups and not policy.allow_cycles:
        out.append(
            CheckFailure(check=C.B4, message=f"cycle(s) {_names(groups)} but allow_cycles is false")
        )
        return out
    allowed = r.OPTIONAL_TYPES | r.CYCLE_ANCHOR_TYPES
    for group in groups:
        bad = sorted(n for n in group if topo.nodes[n].type not in allowed)
        if bad:
            out.append(
                CheckFailure(
                    check=C.B4, message=f"cycle {sorted(group)} passes through non-optional {bad}"
                )
            )
    non_optional = {n for n, node in topo.nodes.items() if node.type not in r.OPTIONAL_TYPES}
    for group in topo.cyclic_groups(non_optional):
        if group <= {n for n in non_optional if topo.nodes[n].type in r.CYCLE_ANCHOR_TYPES}:
            out.append(
                CheckFailure(check=C.B4, message=f"cycle {sorted(group)} contains no optional node")
            )
    return out


def _names(groups: list[set[str]]) -> list[list[str]]:
    return [sorted(g) for g in groups]


# -- B6 and B9 (conditions) -----------------------------------------------------------


def check_conditions(graph: Graph, topo: Topology, vocabulary: Vocabulary) -> list[CheckFailure]:
    """B6: every condition parses and its e.source_node literals are node IDs of this graph.
    B9: a condition naming a non-active concept (reported by the parser as
    `concept_not_active`)."""
    out: list[CheckFailure] = []
    for edge in graph.edges:
        if edge.condition is None:
            continue
        loc = _edge_loc(edge)
        try:
            parse(edge.condition, vocabulary)
        except ConditionError as e:
            check = C.B9 if e.code == "concept_not_active" else C.B6
            out.append(CheckFailure(check=check, message=f"condition: {e}", location=loc))
            continue
        for literal in _source_node_literals(edge.condition):
            if literal not in topo.nodes:
                out.append(
                    CheckFailure(
                        check=C.B6,
                        message=f"e.source_node {literal!r} is not a node of this graph",
                        location=loc,
                    )
                )
    return out


def _source_node_literals(condition: str) -> list[str]:
    """String literals compared with `e.source_node` in an already-parsed condition.

    Reads Python's syntax tree of the text only (no evaluation); `parse` has already
    accepted the text, so the shape is known.
    """
    literals: list[str] = []
    for node in ast.walk(ast.parse(condition, mode="eval")):
        if not (
            isinstance(node, ast.Compare)
            and isinstance(node.left, ast.Attribute)
            and node.left.attr == "source_node"
        ):
            continue
        for right in node.comparators:
            values = right.elts if isinstance(right, ast.List) else [right]
            literals += [
                v.value for v in values if isinstance(v, ast.Constant) and isinstance(v.value, str)
            ]
    return literals


# -- B7 ------------------------------------------------------------------------------


def check_b7(graph: Graph, vocabulary: Vocabulary, template_ids: Set[str]) -> list[CheckFailure]:
    """Every ASSESS_REGION (covers, input) has a template, which names the node's own covers
    and input (V7-3); the schema ID matches its covers, and the vocabulary can generate its
    output schema (incl. the side-crop variant)."""
    out: list[CheckFailure] = []
    for node in graph.nodes:
        if not isinstance(node, AssessRegionNode):
            continue
        loc = node_location(node.id)
        if node.prompt_template not in template_ids:
            out.append(
                CheckFailure(
                    check=C.B7,
                    message=f"template {node.prompt_template!r} not in the library",
                    location=loc,
                )
            )
        own = _own_template(node)
        if own is not None and node.prompt_template != own:
            out.append(
                CheckFailure(
                    check=C.B7,
                    message=f"template {node.prompt_template!r} does not name the node's covers "
                    f"and input, expected {own!r}",
                    location=loc,
                )
            )
        expected = r.OUTPUT_SCHEMA_PREFIX + r.COVERS_SEPARATOR.join(node.covers)
        if node.output_schema != expected:
            out.append(
                CheckFailure(
                    check=C.B7,
                    message=f"output_schema {node.output_schema!r}, expected {expected!r}",
                    location=loc,
                )
            )
        if node.input not in r.INPUT_CROP_SIDES:
            continue  # unknown input: reported by B1
        try:
            vocabulary.region_output_schema(node.covers, crop_side=r.INPUT_CROP_SIDES[node.input])
        except (KeyError, ValueError) as e:
            out.append(
                CheckFailure(
                    check=C.B7,
                    message=f"no output schema for covers {node.covers} with input "
                    f"{node.input!r}: {e}",
                    location=loc,
                )
            )
    return out


def _own_template(node: AssessRegionNode) -> str | None:
    """assess_region:<covers joined by +>[:crop_<side>] (§3.4 B7), or None for an unknown
    input (reported by B1)."""
    if node.input not in r.INPUT_CROP_SIDES:
        return None
    side = r.INPUT_CROP_SIDES[node.input]
    crop = "" if side is None else r.CROP_TEMPLATE_SUFFIX + side.value
    return r.ASSESS_TEMPLATE_PREFIX + r.COVERS_SEPARATOR.join(node.covers) + crop


# -- B9 ------------------------------------------------------------------------------


def check_b9(
    graph: Graph,
    topo: Topology,
    vocabulary: Vocabulary,
    *,
    require_vocabulary_hash: bool,
    classifier_concepts: Set[str] | None = None,
) -> list[CheckFailure]:
    """Active concepts in ZOOM/PROBE parameters and edge text; SECOND_READ targets (decision
    0019); the vocabulary hash. (Concepts in conditions: `check_conditions`.)"""
    out: list[CheckFailure] = []
    for node in graph.nodes:
        if isinstance(node, SecondReadNode):
            out += _second_read_targets(node, graph, topo, vocabulary, classifier_concepts)
    for node in graph.nodes:
        if isinstance(node, ZoomNode | ProbeNode):
            status = _status(vocabulary, node.concept)
            if status is not ConceptStatus.ACTIVE:
                out.append(
                    CheckFailure(
                        check=C.B9,
                        message=f"{node.type.value} concept {node.concept!r} is "
                        f"{'unknown' if status is None else status.value}, not active",
                        location=node_location(node.id),
                    )
                )

    identifiers = {t.value for t in NodeType} | r.RELATIONS | r.VARIANT_CODES | set(topo.nodes)
    for edge in graph.edges:
        for text in (edge.guidance, edge.pitfalls):
            for token in _CAPS_TOKEN.findall(text or ""):
                problem = _text_token_problem(token, vocabulary, identifiers)
                if problem:
                    out.append(CheckFailure(check=C.B9, message=problem, location=_edge_loc(edge)))

    out += _vocabulary_hash(graph, vocabulary, require=require_vocabulary_hash)
    return out


def _second_read_targets(
    node: SecondReadNode,
    graph: Graph,
    topo: Topology,
    vocabulary: Vocabulary,
    classifier_concepts: Set[str] | None,
) -> list[CheckFailure]:
    """Decision 0019: at least one target; none twice; each active, covered by the classifier
    table (when given; the validator reports the check as skipped otherwise) and asked by a
    region of every ASSESS_REGION node the SECOND_READ hangs off."""
    loc = node_location(node.id)
    if not node.concepts:
        return [
            CheckFailure(
                check=C.B9, message=f"SECOND_READ {node.id} has no target concepts", location=loc
            )
        ]
    out: list[CheckFailure] = []
    seen: set[str] = set()
    active: list[str] = []
    for concept in node.concepts:
        if concept in seen:
            out.append(
                CheckFailure(
                    check=C.B9, message=f"SECOND_READ lists concept {concept!r} twice", location=loc
                )
            )
            continue
        seen.add(concept)
        status = _status(vocabulary, concept)
        if status is not ConceptStatus.ACTIVE:
            out.append(
                CheckFailure(
                    check=C.B9,
                    message=f"SECOND_READ concept {concept!r} is "
                    f"{'unknown' if status is None else status.value}, not active",
                    location=loc,
                )
            )
            continue
        active.append(concept)
        if classifier_concepts is not None and concept not in classifier_concepts:
            out.append(
                CheckFailure(
                    check=C.B9,
                    message=f"SECOND_READ concept {concept!r} is not covered by the "
                    "classifier table",
                    location=loc,
                )
            )
    for owner in _hangs_off(node.id, graph, topo):
        asked: set[str] = set()
        for region in owner.covers:
            try:
                questions = vocabulary.question_set(region)
            except KeyError:
                continue  # an unknown region is I1's and B7's to report
            asked |= {*questions.finding_concepts, *questions.yes_no_concepts}
        for concept in active:
            if concept not in asked:
                out.append(
                    CheckFailure(
                        check=C.B9,
                        message=f"SECOND_READ concept {concept!r} is not asked by {owner.id} "
                        f"({', '.join(owner.covers)}), which {node.id} hangs off",
                        location=loc,
                    )
                )
    return out


def _hangs_off(node_id: str, graph: Graph, topo: Topology) -> list[AssessRegionNode]:
    """The ASSESS_REGION nodes an optional node hangs off: a TRIGGERS edge's source, and for
    an OPTION edge, each ASSESS_REGION whose NEXT edge enters that DECIDE."""
    owners: dict[str, AssessRegionNode] = {}
    for edge in graph.edges:
        if edge.target != node_id or edge.relation not in (r.OPTION, r.TRIGGERS):
            continue
        source = topo.nodes.get(edge.source)
        if isinstance(source, AssessRegionNode):
            owners[source.id] = source
        elif source is not None and source.type is NodeType.DECIDE:
            for into in graph.edges:
                before = topo.nodes.get(into.source)
                if (
                    into.target == source.id
                    and into.relation == r.NEXT
                    and isinstance(before, AssessRegionNode)
                ):
                    owners[before.id] = before
    return list(owners.values())


def _text_token_problem(token: str, vocabulary: Vocabulary, identifiers: set[str]) -> str | None:
    """Decision 0009 (Q6h): a vocabulary concept ID that is not active, or an all-caps token
    with an underscore that names no concept or graph identifier; other caps tokens pass."""
    status = _status(vocabulary, token)
    if status is not None:
        if status in _NAMEABLE_STATUSES:
            return None
        return f"edge text names {token!r}, which is {status.value}, not active"
    if "_" in token and token not in identifiers:
        return f"edge text names unknown concept {token!r}"
    return None


def _status(vocabulary: Vocabulary, concept_id: str) -> ConceptStatus | None:
    try:
        return vocabulary.concept(concept_id).status
    except KeyError:
        return None


def _vocabulary_hash(graph: Graph, vocabulary: Vocabulary, *, require: bool) -> list[CheckFailure]:
    recorded = graph.vocabulary_sha256
    if recorded is None:
        if require:
            return [CheckFailure(check=C.B9, message="vocabulary_sha256 is not recorded")]
        return []
    try:
        actual = vocabulary.sha256
    except VocabularyError:
        return [
            CheckFailure(
                check=C.B9,
                message="cannot verify vocabulary_sha256: vocabulary not loaded from a file",
            )
        ]
    if recorded != actual:
        return [
            CheckFailure(
                check=C.B9,
                message=f"vocabulary_sha256 {recorded[:12]}... != vocabulary file {actual[:12]}...",
            )
        ]
    return []
