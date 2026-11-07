"""RadGraph F1 as defined in P04 (spec v0.7 §10.2, §10.3; P04 p. 9): entities match on exact
tokens and entity label; relations match on both endpoint entities and the relation type;
score = mean(entity F1, relation F1). Entities and relations are sets, and a zero denominator
gives 0, as in P04's reference implementation. Annotations are in RadGraph's JSON form; the
extraction model is a stub."""

from collections.abc import Sequence
from typing import Any

import pytest

from chestxpg.evaluation import (
    EvaluationError,
    RadGraphEvaluator,
    ReportPair,
    StubRadGraphModel,
    parse_annotation,
    radgraph_f1,
    set_f1,
)
from tests.unit.evaluation.conftest import study

Entity = tuple[str, str, str, list[tuple[str, str]]]  # id, tokens, label, relations (type, id)


def annotation(*entities: Entity) -> dict[str, Any]:
    """A report's annotation in RadGraph's JSON form."""
    return {
        "text": "ignored",
        "entities": {
            entity_id: {
                "tokens": tokens,
                "label": entity_label,
                "start_ix": n,
                "end_ix": n,
                "relations": [[kind, target] for kind, target in relations],
            }
            for n, (entity_id, tokens, entity_label, relations) in enumerate(entities)
        },
    }


def f1(generated: dict[str, Any], reference: dict[str, Any]) -> tuple[float, float, float]:
    score = radgraph_f1(parse_annotation(generated), parse_annotation(reference))
    return score.entity_f1, score.relation_f1, score.score


EFFUSION_LEFT = annotation(
    ("1", "effusion", "OBS-DP", [("located_at", "2")]),
    ("2", "left", "ANAT-DP", []),
)


# ---------------------------------------------------------------------------
# the F1 arithmetic, hand-computed
# ---------------------------------------------------------------------------


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("reference", "generated", "expected"),
    [
        (set(), set(), 0.0),  # zero denominators give 0 (P04 reference implementation)
        ({"a"}, set(), 0.0),
        (set(), {"a"}, 0.0),
        ({"a"}, {"a"}, 1.0),
        ({"a", "b"}, {"a", "b", "c"}, 0.8),  # P 2/3, R 1
        ({"a", "b", "c"}, {"a", "d"}, 0.4),  # P 1/2, R 1/3
        ({"a"}, {"b"}, 0.0),
    ],
)
def test_set_f1(reference: set[str], generated: set[str], expected: float) -> None:
    assert set_f1(reference, generated) == pytest.approx(expected)


@pytest.mark.integrity
def test_identical_annotations_score_one() -> None:
    assert f1(EFFUSION_LEFT, EFFUSION_LEFT) == (1.0, 1.0, 1.0)


@pytest.mark.integrity
def test_a_partial_match() -> None:
    """Entities: 1 shared of 2 generated and 3 reference: P 1/2, R 1/3, F1 0.4. Relations:
    none shared: 0. Score (0.4 + 0) / 2."""
    reference = annotation(
        ("1", "effusion", "OBS-DP", [("located_at", "2"), ("located_at", "3")]),
        ("2", "right", "ANAT-DP", []),
        ("3", "pleural", "ANAT-DP", []),
    )

    assert f1(EFFUSION_LEFT, reference) == pytest.approx((0.4, 0.0, 0.2))


@pytest.mark.integrity
def test_same_tokens_with_another_label_do_not_match() -> None:
    generated = annotation(("1", "effusion", "OBS-U", []))
    reference = annotation(("1", "effusion", "OBS-DP", []))

    assert f1(generated, reference)[0] == 0.0


@pytest.mark.integrity
def test_tokens_match_exactly_including_case() -> None:
    generated = annotation(("1", "Effusion", "OBS-DP", []))
    reference = annotation(("1", "effusion", "OBS-DP", []))

    assert f1(generated, reference)[0] == 0.0


@pytest.mark.integrity
def test_a_relation_of_another_type_does_not_match() -> None:
    generated = annotation(
        ("1", "effusion", "OBS-DP", [("located_at", "2")]), ("2", "left", "ANAT-DP", [])
    )
    reference = annotation(
        ("1", "effusion", "OBS-DP", [("modify", "2")]), ("2", "left", "ANAT-DP", [])
    )

    assert f1(generated, reference) == (1.0, 0.0, 0.5)


@pytest.mark.integrity
def test_a_relation_needs_both_endpoints_with_their_labels() -> None:
    """Entities: 1 of 2 on each side: F1 0.5. The relation's source label differs: 0."""
    generated = annotation(
        ("1", "effusion", "OBS-U", [("located_at", "2")]), ("2", "left", "ANAT-DP", [])
    )

    assert f1(generated, EFFUSION_LEFT) == pytest.approx((0.5, 0.0, 0.25))


@pytest.mark.integrity
def test_a_relation_has_a_direction() -> None:
    generated = annotation(
        ("1", "effusion", "OBS-DP", []), ("2", "left", "ANAT-DP", [("located_at", "1")])
    )

    assert f1(generated, EFFUSION_LEFT) == (1.0, 0.0, 0.5)


@pytest.mark.integrity
def test_repeated_entities_count_once() -> None:
    generated = annotation(
        ("1", "effusion", "OBS-DP", [("located_at", "2")]),
        ("2", "left", "ANAT-DP", []),
        ("3", "effusion", "OBS-DP", [("located_at", "2")]),
    )

    assert f1(generated, EFFUSION_LEFT) == (1.0, 1.0, 1.0)


@pytest.mark.integrity
def test_matching_entities_without_relations_on_either_side_score_one_half() -> None:
    """Relation F1 over two empty sets is 0, as in P04's reference implementation: a short
    normal report scores 0.5 against an identical one. Kept on purpose, for comparability with
    P04 (researcher decision 2026-11-07; decision 0015)."""
    normal = annotation(("1", "pneumothorax", "OBS-DA", []))

    assert f1(normal, normal) == (1.0, 0.0, 0.5)


@pytest.mark.integrity
def test_an_empty_annotation_scores_zero() -> None:
    empty = annotation()

    assert f1(empty, EFFUSION_LEFT) == (0.0, 0.0, 0.0)
    assert f1(empty, empty) == (0.0, 0.0, 0.0)


# ---------------------------------------------------------------------------
# reading RadGraph's JSON form
# ---------------------------------------------------------------------------


def test_parsing_reads_entities_and_relations() -> None:
    parsed = parse_annotation(EFFUSION_LEFT)

    assert {(e.tokens, e.label) for e in parsed.entities} == {
        ("effusion", "OBS-DP"),
        ("left", "ANAT-DP"),
    }
    ((relation),) = parsed.relations
    assert (relation.source.tokens, relation.target.tokens, relation.type) == (
        "effusion",
        "left",
        "located_at",
    )


@pytest.mark.parametrize(
    ("broken", "message"),
    [
        ({"text": "secret words"}, "entities"),
        ({"entities": {"1": {"label": "OBS-DP", "relations": []}}}, "tokens"),
        ({"entities": {"1": {"tokens": "secret words", "relations": []}}}, "label"),
        (
            {
                "entities": {
                    "1": {"tokens": "secret words", "label": "OBS-DP", "relations": [["x"]]}
                }
            },
            "relation",
        ),
        (
            {
                "entities": {
                    "1": {"tokens": "secret words", "label": "OBS-DP", "relations": [["x", "9"]]}
                }
            },
            "9",
        ),
    ],
)
def test_a_malformed_annotation_is_an_error_without_its_text(
    broken: dict[str, Any], message: str
) -> None:
    with pytest.raises(EvaluationError, match=message) as caught:
        parse_annotation(broken)

    assert "secret" not in str(caught.value)


def test_an_entity_without_relations_has_none() -> None:
    parsed = parse_annotation({"entities": {"1": {"tokens": "heart", "label": "ANAT-DP"}}})

    assert parsed.relations == frozenset()


# ---------------------------------------------------------------------------
# the evaluator
# ---------------------------------------------------------------------------

PAIRS = [
    ReportPair(study_hash=study(1), generated="gen one", reference="ref one"),
    ReportPair(study_hash=study(2), generated="unlisted", reference="ref one"),
]


class Recording(StubRadGraphModel):
    def __init__(self, table: dict[str, dict[str, Any]]) -> None:
        super().__init__(table)
        self.batches: list[list[str]] = []

    def annotate(self, texts: Sequence[str]) -> list[dict[str, Any]]:
        self.batches.append(list(texts))
        return super().annotate(texts)


def test_the_evaluator_scores_each_pair_and_annotates_each_text_once() -> None:
    model = Recording({"gen one": EFFUSION_LEFT, "ref one": EFFUSION_LEFT})
    evaluator = RadGraphEvaluator(model)

    first, second = evaluator.score(PAIRS)

    assert model.batches == [["gen one", "ref one", "unlisted"]]
    assert first.measures == {"entity_f1": 1.0, "relation_f1": 1.0, "radgraph_f1": 1.0}
    assert second.measures == {"entity_f1": 0.0, "relation_f1": 0.0, "radgraph_f1": 0.0}
    assert (first.evaluator, first.simulated, first.checkpoint_sha256) == ("radgraph", True, None)


def test_the_evaluator_is_deterministic_and_batching_does_not_change_it() -> None:
    evaluator = RadGraphEvaluator(StubRadGraphModel({"gen one": EFFUSION_LEFT}))

    batch = evaluator.score(PAIRS)

    assert evaluator.score(PAIRS) == batch
    assert [evaluator.score([p])[0] for p in PAIRS] == batch
