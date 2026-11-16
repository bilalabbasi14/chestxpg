"""SECOND_READ target concepts in the validator (B9; spec v0.7 §3.2, §3.4 B9, §7.3 E1;
decision 0019).

A SECOND_READ names the concepts it reads. Each must be active, covered by the classifier
table, and asked by a region of the ASSESS_REGION node it hangs off: the TRIGGERS source, or
for an OPTION, the ASSESS_REGION whose NEXT edge enters that DECIDE. Without the classifier
table the check cannot run, so a graph with a SECOND_READ is reported as skipped.
"""

from typing import Any

import pytest

from chestxpg.validation import CheckId, ValidationResult, validate
from chestxpg.vocab import Vocabulary
from tests.unit.validation.conftest import backbone_data, failed_checks, graph_from

C = CheckId
TARGETS = "SECOND_READ has no target concepts yet"
# The fixture classifier table's concepts: AIR_LEAK is active but not covered.
CLASSIFIER = frozenset({"BIG_HEART", "PLEURAL_FLUID", "LUNG_SPOT"})


def _with_second_read(
    concepts: list[str], *, after: str = "decide_heart", relation: str = "OPTION"
) -> dict[str, Any]:
    """The backbone with one SECOND_READ hanging off `after` (a DECIDE by OPTION, or an
    ASSESS_REGION by TRIGGERS), returning to `after`'s NEXT target."""
    data = backbone_data()
    (back,) = [
        e["target"] for e in data["edges"] if e["source"] == after and e["relation"] == "NEXT"
    ]
    data["nodes"].append({"id": "second_read", "type": "SECOND_READ", "concepts": concepts})
    data["edges"] += [
        {
            "source": after,
            "target": "second_read",
            "relation": relation,
            "condition": "any(e.assertion=='indeterminate')",
            "guidance": "Ask the classifier for a second read.",
        },
        {"source": "second_read", "target": back, "relation": "NEXT"},
    ]
    return data


def _validate(
    data: dict[str, Any],
    vocab: Vocabulary,
    templates: frozenset[str],
    classifier: frozenset[str] | None = CLASSIFIER,
) -> ValidationResult:
    return validate(graph_from(data), vocab, templates, classifier_concepts=classifier)


def _b9(result: ValidationResult) -> list[str]:
    return [f.message for f in result.failed if f.check is C.B9]


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_a_second_read_of_a_concept_asked_where_it_hangs_off_validates_clean(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    result = _validate(_with_second_read(["BIG_HEART"]), vocab, templates)

    assert result.ok, result.failed


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_a_triggered_second_read_is_placed_by_its_assess_region_node(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    data = _with_second_read(["PLEURAL_FLUID"], after="assess_pleura", relation="TRIGGERS")

    assert _validate(data, vocab, templates).ok


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_several_target_concepts_are_allowed(vocab: Vocabulary, templates: frozenset[str]) -> None:
    """One classifier call reads every target: here both concepts the pleura asks."""
    data = _with_second_read(["PLEURAL_FLUID", "AIR_LEAK"], after="decide_pleura")

    assert _validate(data, vocab, templates, CLASSIFIER | {"AIR_LEAK"}).ok


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_a_second_read_without_target_concepts_fails_b9(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    result = _validate(_with_second_read([]), vocab, templates)

    assert failed_checks(result) == {C.B9}
    assert any("no target concepts" in m for m in _b9(result))


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_a_target_concept_listed_twice_fails_b9(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    result = _validate(_with_second_read(["BIG_HEART", "BIG_HEART"]), vocab, templates)

    assert failed_checks(result) == {C.B9}
    assert any("'BIG_HEART' twice" in m for m in _b9(result))


@pytest.mark.xfail(strict=True, reason=TARGETS)
@pytest.mark.parametrize(("concept", "status"), [("OLD_SCAR", "candidate"), ("NO_SUCH", "unknown")])
def test_a_target_concept_that_is_not_active_fails_b9(
    vocab: Vocabulary, templates: frozenset[str], concept: str, status: str
) -> None:
    result = _validate(_with_second_read([concept]), vocab, templates)

    assert failed_checks(result) == {C.B9}
    assert any(f"{concept!r} is {status}, not active" in m for m in _b9(result))


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_a_target_concept_the_classifier_table_does_not_cover_fails_b9(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    """AIR_LEAK is active and asked in the pleura, but no table row maps to it."""
    result = _validate(_with_second_read(["AIR_LEAK"], after="decide_pleura"), vocab, templates)

    assert failed_checks(result) == {C.B9}
    assert _b9(result) == ["SECOND_READ concept 'AIR_LEAK' is not covered by the classifier table"]


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_a_target_concept_not_asked_where_the_node_hangs_off_fails_b9(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    """PLEURAL_FLUID is active and covered, but the heart does not ask it."""
    result = _validate(_with_second_read(["PLEURAL_FLUID"]), vocab, templates)

    assert failed_checks(result) == {C.B9}
    assert _b9(result) == [
        "SECOND_READ concept 'PLEURAL_FLUID' is not asked by assess_heart (heart), "
        "which second_read hangs off"
    ]
    (failure,) = result.failed
    assert failure.location == "node:second_read"


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_without_the_classifier_table_a_second_read_is_skipped_not_passed(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    result = _validate(_with_second_read(["BIG_HEART"]), vocab, templates, classifier=None)

    assert result.failed == []
    (skipped,) = result.skipped
    assert skipped.check is C.B9 and "classifier table" in skipped.reason
    assert not result.ok


@pytest.mark.xfail(strict=True, reason=TARGETS)
def test_without_the_classifier_table_a_graph_with_no_second_read_is_unaffected(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    result = _validate(backbone_data(), vocab, templates, classifier=None)

    assert result.ok and result.skipped == []
