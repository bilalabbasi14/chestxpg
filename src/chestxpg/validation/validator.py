"""Graph validator: invariants I1-I4 and structural checks B1-B9 (spec §3.4; decision 0009).

`validate` runs every check and collects every failure; it never stops at the first.
Checks that need a well-formed topology (one START, one END, unique node IDs, no dangling
edge) are reported as skipped when that precondition fails, never as passed.
"""

from collections.abc import Sequence, Set
from pathlib import Path

from pydantic import ValidationError

from chestxpg.graph.errors import GraphFileError
from chestxpg.graph.io import load_graph
from chestxpg.graph.models import Graph
from chestxpg.validation import _structure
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
) -> ValidationResult:
    """Run every check; `template_ids` is the template library used by B7.

    `require_vocabulary_hash`: a graph without `vocabulary_sha256` fails B9 (always set by
    `validate_and_freeze`); a recorded hash is compared either way. `dev_texts`: DEV report
    texts for the B8 8-token overlap rule, when available.
    """
    topo = Topology.of(graph)
    failed: list[CheckFailure] = []
    skipped: list[SkippedCheck] = []

    failed += _structure.check_b1(graph, topo)
    failed += _structure.check_b2(graph, topo)
    failed += _structure.check_b3(graph, topo)
    failed += _structure.check_b4(graph, topo)
    failed += _structure.check_conditions(graph, topo, vocabulary)
    failed += _structure.check_b7(graph, vocabulary, template_ids)
    failed += _structure.check_b9(
        graph, topo, vocabulary, require_vocabulary_hash=require_vocabulary_hash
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
) -> ValidationResult:
    """Load and validate a graph file. A file that does not load (invalid JSON, unknown node
    type or field, ...) fails B1 ("valid JSON; identifiers from fixed vocabularies")."""
    try:
        graph = load_graph(path)
    except (GraphFileError, ValidationError) as e:
        return ValidationResult(
            failed=[CheckFailure(check=CheckId.B1, message=f"graph file does not load: {e}")]
        )
    return validate(
        graph,
        vocabulary,
        template_ids,
        require_vocabulary_hash=require_vocabulary_hash,
        dev_texts=dev_texts,
    )
