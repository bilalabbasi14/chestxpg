"""Graph validator: invariants I1-I4 and structural checks B1-B9 (spec §3.4; decision 0009).

`validate` runs every check and collects every failure; it never stops at the first.
Checks that need a well-formed topology (one START, one END, unique node IDs, no dangling
edge) are reported as skipped when that precondition fails, never as passed.
"""

from collections.abc import Sequence, Set
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from chestxpg.graph.errors import GraphFileError
from chestxpg.graph.io import load_graph, read_strict_json
from chestxpg.graph.models import Graph, NodeType
from chestxpg.validation import _budget, _invariants, _lint, _structure
from chestxpg.validation._paths import Topology
from chestxpg.validation.result import (
    CheckFailure,
    CheckId,
    SkippedCheck,
    ValidationResult,
)
from chestxpg.vocab.vocabulary import Vocabulary

__all__ = [
    "CheckFailure",
    "CheckId",
    "SkippedCheck",
    "ValidationResult",
    "validate",
    "validate_file",
]


def validate(
    graph: Graph,
    vocabulary: Vocabulary,
    template_ids: Set[str],
    *,
    require_vocabulary_hash: bool = False,
    dev_texts: Sequence[str] | None = None,
    classifier_concepts: Set[str] | None = None,
) -> ValidationResult:
    """Run every check; `template_ids` is the template library used by B7.

    `require_vocabulary_hash`: a graph without `vocabulary_sha256` fails B9 (always set by
    `validate_and_freeze`); a recorded hash is compared either way. `dev_texts`: DEV report
    texts for the B8 8-token overlap rule, when available. `classifier_concepts`: the
    concepts the classifier label table maps to, for B9's SECOND_READ check (decision 0019);
    without them a graph with a SECOND_READ has B9 reported as skipped.
    """
    topo = Topology.of(graph)
    failed: list[CheckFailure] = []
    skipped: list[SkippedCheck] = []

    failed += _invariants.check_i1_static(graph, topo, vocabulary)
    failed += _invariants.check_i3(graph)
    failed += _invariants.check_i4_variants(graph)

    # Checks over START->END paths need a usable topology; otherwise they are skipped.
    path_checks = (CheckId.I1, CheckId.I2, CheckId.I4, CheckId.B5)
    if not topo.well_formed:
        no_paths = "needs one START, one END, unique node IDs and no dangling edge (B2)"
    elif not any(True for _ in topo.simple_paths()):
        no_paths = "no START->END path (B2)"
    else:
        no_paths = ""
    if no_paths:
        skipped += [SkippedCheck(check=c, reason=no_paths) for c in path_checks]
    else:
        failed += _invariants.path_checks(topo, vocabulary)
    failed += _budget.check_b5(graph, topo, paths_available=not no_paths)

    failed += _structure.check_b1(graph, topo)
    failed += _structure.check_b2(graph, topo)
    failed += _structure.check_b3(graph, topo)
    failed += _structure.check_b4(graph, topo)
    failed += _structure.check_conditions(graph, topo, vocabulary)
    failed += _structure.check_b7(graph, vocabulary, template_ids)
    failed += _lint.check_b8(graph, vocabulary, dev_texts)
    failed += _structure.check_b9(
        graph,
        topo,
        vocabulary,
        require_vocabulary_hash=require_vocabulary_hash,
        classifier_concepts=classifier_concepts,
    )
    if classifier_concepts is None and any(n.type is NodeType.SECOND_READ for n in graph.nodes):
        skipped.append(
            SkippedCheck(
                check=CheckId.B9,
                reason="SECOND_READ target concepts need the classifier table, not given",
            )
        )

    order = list(CheckId)
    failed.sort(key=lambda f: order.index(f.check))
    return ValidationResult(failed=failed, skipped=skipped)


def validate_file(
    path: Path,
    vocabulary: Vocabulary,
    template_ids: Set[str],
    *,
    require_vocabulary_hash: bool = False,
    dev_texts: Sequence[str] | None = None,
    classifier_concepts: Set[str] | None = None,
) -> ValidationResult:
    """Load and validate a graph file.

    A file that does not load (invalid JSON, unknown node type or field, ...) fails B1
    ("valid JSON; identifiers from fixed vocabularies"). The one exception is an `input` on
    a GENERATE_REPORT node, which the schema rejects at load time: that is I3 (the writer
    given the image). It is reported as I3, and the rest of the graph is still validated.
    """
    options: dict[str, Any] = {
        "require_vocabulary_hash": require_vocabulary_hash,
        "dev_texts": dev_texts,
        "classifier_concepts": classifier_concepts,
    }
    try:
        return validate(load_graph(path), vocabulary, template_ids, **options)
    except GraphFileError as e:
        load_error = e
    i3, stripped = _strip_report_inputs(path) if load_error.code == "unknown_field" else ([], None)
    if stripped is None:  # something besides a report input keeps the file from loading
        b1 = CheckFailure(check=CheckId.B1, message=f"graph file does not load: {load_error}")
        return ValidationResult(failed=[*i3, b1])
    rest = validate(stripped, vocabulary, template_ids, **options)
    return ValidationResult(failed=[*i3, *rest.failed], skipped=rest.skipped)


def _strip_report_inputs(path: Path) -> tuple[list[CheckFailure], Graph | None]:
    """I3 failures for GENERATE_REPORT nodes with an `input`, and the graph without those
    fields if it then loads (else None, and the load error is B1)."""
    data = read_strict_json(path, GraphFileError)
    nodes = data.get("nodes") if isinstance(data, dict) else None
    if not isinstance(nodes, list):
        return [], None
    i3: list[CheckFailure] = []
    for node in nodes:
        if (
            isinstance(node, dict)
            and node.get("type") == NodeType.GENERATE_REPORT
            and "input" in node
        ):
            i3.append(
                CheckFailure(
                    check=CheckId.I3,
                    message=f"GENERATE_REPORT given input {node['input']!r}; it reads the "
                    "evidence record only",
                    location=f"node:{node.get('id')}",
                )
            )
            del node["input"]
    try:
        return i3, Graph.model_validate(data)
    except ValidationError:
        return i3, None
