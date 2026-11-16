"""Validate a registered graph and freeze it only on a clean result (spec §6 step 1;
decisions 0008, 0009).

`GraphRegistry.freeze()` cannot run the validator itself: `validation` imports `graph`, so
`graph` must not import `validation`. This module closes that gap from the validation side.
"""

from collections.abc import Set

from chestxpg.graph.registry import GraphRegistry, RegistryEntry
from chestxpg.validation.result import ValidationResult
from chestxpg.validation.validator import validate
from chestxpg.vocab.vocabulary import Vocabulary


class GraphValidationError(ValueError):
    """A graph that did not validate cleanly; `result` holds every failure and skip."""

    def __init__(self, graph_id: str, result: ValidationResult) -> None:
        problems = [f"{f.check.value}: {f.message}" for f in result.failed]
        problems += [f"{s.check.value} skipped: {s.reason}" for s in result.skipped]
        super().__init__(f"{graph_id!r} is not valid: " + "; ".join(problems))
        self.graph_id = graph_id
        self.result = result


def validate_and_freeze(
    registry: GraphRegistry,
    graph_id: str,
    vocabulary: Vocabulary,
    template_ids: Set[str],
    classifier_concepts: Set[str] | None = None,
) -> RegistryEntry:
    """Load `graph_id` from the registry (hash verified), validate it with the vocabulary hash
    required, and call `registry.freeze()` only if nothing failed or was skipped.

    Raises `GraphValidationError` (status stays `draft`) or the registry's own errors
    (e.g. `hash_mismatch`, `not_registered`, and freeze's `budget_unresolved`).
    """
    graph = registry.get(graph_id)
    result = validate(
        graph,
        vocabulary,
        template_ids,
        require_vocabulary_hash=True,
        classifier_concepts=classifier_concepts,
    )
    if not result.ok:
        raise GraphValidationError(graph_id, result)
    return registry.freeze(graph_id)
