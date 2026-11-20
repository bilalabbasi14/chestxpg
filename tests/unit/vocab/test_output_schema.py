"""Per-node output schemas `region_findings_v2:<covers>` (spec §3.2, §4.1, §4.5; decision 0004).

Shape: {"findings": [...], "yes_no": [...]}. Findings items are per (region, concept);
`absent` only appears as a yes/no answer for an asked pertinent-negative concept.
"""

import json
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator

from chestxpg.enums import Side
from chestxpg.vocab import Vocabulary
from tests.unit.vocab.conftest import VALID_MINIMAL

INACTIVE = ["ZETA", "ETA", "THETA", "IOTA"]


def _finding(region: str, concept: str, **overrides: str) -> dict[str, str]:
    item = {
        "region": region,
        "concept": concept,
        "assertion": "present_definite",
        "side": "right",
        "zone": "n/a",
    }
    item.update(overrides)
    return item


def _other(region: str, **overrides: str) -> dict[str, str]:
    item = {
        "region": region,
        "concept": "OTHER",
        "other_text": "small nodule",
        "assertion": "present_probable",
    }
    item.update(overrides)
    return item


def _answer(region: str, concept: str, answer: str = "absent") -> dict[str, str]:
    return {"region": region, "concept": concept, "answer": answer}


def _output(findings: list[Any] | None = None, yes_no: list[Any] | None = None) -> dict[str, Any]:
    return {"findings": findings or [], "yes_no": yes_no or []}


def _valid(schema: dict[str, Any], instance: dict[str, Any]) -> bool:
    return Draft202012Validator(schema).is_valid(instance)


def _schema(vocab: Vocabulary, *covers: str, crop_side: Side | None = None) -> dict[str, Any]:
    schema = vocab.region_output_schema(list(covers), crop_side=crop_side)
    Draft202012Validator.check_schema(schema)
    return schema


# ---------------------------------------------------------------------------
# concept enum: asked concepts + OTHER
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("concept", ["ALPHA", "BETA", "GAMMA"])
def test_asked_concept_is_accepted(vocab: Vocabulary, concept: str) -> None:
    zone = "upper" if concept != "BETA" else "n/a"
    finding = _finding("region_right", concept, zone=zone)

    assert _valid(_schema(vocab, "region_right"), _output([finding]))


def test_other_is_accepted(vocab: Vocabulary) -> None:
    assert _valid(_schema(vocab, "region_right"), _output([_other("region_right")]))


@pytest.mark.parametrize("concept", ["DELTA", "EPSILON", "NOPE"])
def test_unasked_concept_is_rejected(vocab: Vocabulary, concept: str) -> None:
    finding = _finding("region_right", concept)

    assert not _valid(_schema(vocab, "region_right"), _output([finding]))


@pytest.mark.integrity
@pytest.mark.parametrize("concept", INACTIVE)
def test_inactive_concept_is_rejected(vocab: Vocabulary, concept: str) -> None:
    finding = _finding("region_right", concept)

    assert not _valid(_schema(vocab, "region_right"), _output([finding]))


@pytest.mark.integrity
def test_inactive_concepts_never_appear_in_schemas(vocab: Vocabulary) -> None:
    schemas = [_schema(vocab, r) for r in vocab.region_ids()]
    schemas.append(_schema(vocab, *vocab.region_ids()))

    for schema in schemas:
        text = json.dumps(schema)
        for concept_id in INACTIVE:
            assert f'"{concept_id}"' not in text


def test_empty_output_is_accepted(vocab: Vocabulary) -> None:
    assert _valid(_schema(vocab, "region_right"), _output())


@pytest.mark.parametrize("key", ["findings", "yes_no"])
def test_top_level_keys_are_required(vocab: Vocabulary, key: str) -> None:
    instance = _output()
    del instance[key]

    assert not _valid(_schema(vocab, "region_right"), instance)


def test_extra_properties_are_rejected(vocab: Vocabulary) -> None:
    schema = _schema(vocab, "region_right")
    finding = _finding("region_right", "ALPHA", zone="upper")

    assert not _valid(schema, {**_output(), "notes": "x"})
    assert not _valid(schema, _output([{**finding, "confidence": "high"}]))


def test_unknown_region_raises_key_error(vocab: Vocabulary) -> None:
    with pytest.raises(KeyError):
        vocab.region_output_schema(["region_nowhere"])


@pytest.mark.parametrize("covers", [[], ["region_right", "region_right"]])
def test_schema_needs_distinct_regions(vocab: Vocabulary, covers: list[str]) -> None:
    with pytest.raises(ValueError, match="covers"):
        vocab.region_output_schema(covers)


def test_yes_no_answers_need_not_be_complete(vocab: Vocabulary) -> None:
    """An unanswered yes/no question yields no entry; it is not a parse failure."""
    schema = _schema(vocab, "region_right")

    assert _valid(schema, _output(yes_no=[_answer("region_right", "ALPHA")]))


def test_region_without_pertinent_negatives_accepts_no_yes_no() -> None:
    data = yaml.safe_load(VALID_MINIMAL.read_text(encoding="utf-8"))
    data["regions"]["region_mixed"]["asks"] = ["DELTA"]  # DELTA is not a pertinent negative
    schema = Vocabulary(data).region_output_schema(["region_mixed"])
    Draft202012Validator.check_schema(schema)

    assert _valid(schema, _output([_finding("region_mixed", "DELTA", side="left")]))
    assert not _valid(schema, _output(yes_no=[_answer("region_mixed", "DELTA")]))


# ---------------------------------------------------------------------------
# assertions per concept; absent only through yes/no (D3, D12); R2
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("assertion", ["present_definite", "present_probable", "indeterminate"])
def test_findings_assertions_from_concept(vocab: Vocabulary, assertion: str) -> None:
    finding = _finding("region_right", "ALPHA", zone="upper", assertion=assertion)

    assert _valid(_schema(vocab, "region_right"), _output([finding]))


def test_assertion_not_listed_for_concept_is_rejected(vocab: Vocabulary) -> None:
    finding = _finding("region_mixed", "DELTA", side="left", assertion="indeterminate")

    assert not _valid(_schema(vocab, "region_mixed"), _output([finding]))


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("region", "concept"), [("region_right", "ALPHA"), ("region_right", "BETA")]
)
def test_findings_list_never_absent(vocab: Vocabulary, region: str, concept: str) -> None:
    zone = "upper" if concept == "ALPHA" else "n/a"
    finding = _finding(region, concept, zone=zone, assertion="absent")

    assert not _valid(_schema(vocab, region), _output([finding]))


@pytest.mark.integrity
def test_other_cannot_be_absent(vocab: Vocabulary) -> None:
    other = _other("region_right", assertion="absent")

    assert not _valid(_schema(vocab, "region_right"), _output([other]))


@pytest.mark.parametrize(
    "answer", ["present_definite", "present_probable", "indeterminate", "absent"]
)
def test_yes_no_answer_for_pertinent_negative(vocab: Vocabulary, answer: str) -> None:
    yes_no = [_answer("region_right", "ALPHA", answer), _answer("region_right", "GAMMA", answer)]

    assert _valid(_schema(vocab, "region_right"), _output(yes_no=yes_no))


def test_yes_no_answer_not_listed_for_concept_is_rejected(vocab: Vocabulary) -> None:
    assert not _valid(
        _schema(vocab, "region_right"), _output(yes_no=[_answer("region_right", "ALPHA", "maybe")])
    )


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("region", "concept"),
    [
        ("region_right", "BETA"),  # asked, not pertinent negative
        ("region_mixed", "DELTA"),  # asked, not pertinent negative
        ("region_right", "EPSILON"),  # pertinent negative, not asked here
        ("region_right", "OTHER"),
    ],
)
def test_yes_no_only_for_asked_pertinent_negatives(
    vocab: Vocabulary, region: str, concept: str
) -> None:
    assert not _valid(_schema(vocab, region), _output(yes_no=[_answer(region, concept)]))


# ---------------------------------------------------------------------------
# side, zone, severity
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("region", "concept", "allowed"),
    [
        ("region_right", "GAMMA", {"right"}),
        ("region_left", "GAMMA", {"left"}),
        # more than one side left: the vocabulary lists n/a ("not specified"), as v0.2 does
        ("region_mixed", "GAMMA", {"right", "left", "bilateral", "n/a"}),
        ("region_mixed", "DELTA", {"left", "bilateral", "n/a"}),
        ("region_none", "EPSILON", {"n/a"}),
    ],
)
def test_side_is_concept_sides_intersect_region_sides(
    vocab: Vocabulary, region: str, concept: str, allowed: set[str]
) -> None:
    schema = _schema(vocab, region)
    for side in Side:
        finding = _finding(region, concept, side=side.value)
        assert _valid(schema, _output([finding])) == (side.value in allowed), side


def test_zone_values_from_concept(vocab: Vocabulary) -> None:
    schema = _schema(vocab, "region_right")

    for zone, ok in [("upper", True), ("lower", True), ("middle", False), ("n/a", True)]:
        finding = _finding("region_right", "ALPHA", zone=zone)
        assert _valid(schema, _output([finding])) == ok, zone


@pytest.mark.integrity
def test_zone_na_allowed_for_every_zone_applicable_concept(vocab: Vocabulary) -> None:
    """The VLM may leave the zone unspecified instead of guessing it: the vocabulary lists
    n/a in every zone list (as v0.2 does, C1)."""
    schema = _schema(vocab, "region_right", "region_left")
    alpha = next(c for c in _fixture_concepts() if c["id"] == "ALPHA")
    assert "n/a" in alpha["zone"]["values"]

    assert _valid(schema, _output([_finding("region_right", "ALPHA", zone="n/a")]))
    assert _valid(schema, _output([_finding("region_left", "ALPHA", side="left", zone="n/a")]))


def test_generator_adds_no_na_the_vocabulary_does_not_list() -> None:
    """Vocabulary v0.2 lists n/a (C1), so the generator's interim override is gone: a side or
    zone list without n/a gives an enum without it."""
    data: dict[str, Any] = yaml.safe_load(VALID_MINIMAL.read_text(encoding="utf-8"))
    data["regions"]["region_mixed"]["sides_allowed"].remove("n/a")
    for concept in data["concepts"]:
        if concept["id"] in ("ALPHA", "GAMMA"):
            concept["side"]["values"].remove("n/a")
        if concept["id"] == "ALPHA":
            concept["zone"]["values"].remove("n/a")
    vocab = Vocabulary(data)

    mixed = _schema(vocab, "region_mixed")
    assert not _valid(mixed, _output([_finding("region_mixed", "GAMMA", side="n/a")]))
    assert _valid(mixed, _output([_finding("region_mixed", "GAMMA", side="bilateral")]))
    right = _schema(vocab, "region_right")
    assert not _valid(right, _output([_finding("region_right", "ALPHA", zone="n/a")]))


def _fixture_concepts() -> list[dict[str, Any]]:
    concepts: list[dict[str, Any]] = yaml.safe_load(VALID_MINIMAL.read_text(encoding="utf-8"))[
        "concepts"
    ]
    return concepts


@pytest.mark.integrity
def test_side_na_only_when_side_is_not_fixed(vocab: Vocabulary) -> None:
    """n/a side is allowed where a side must be chosen, not where region or crop fixes it."""
    mixed = _schema(vocab, "region_mixed")
    right = _schema(vocab, "region_right")
    crop = _schema(vocab, "region_mixed", crop_side=Side.LEFT)

    assert _valid(mixed, _output([_finding("region_mixed", "GAMMA", side="n/a")]))
    assert not _valid(right, _output([_finding("region_right", "GAMMA", side="n/a")]))
    assert not _valid(crop, _output([_finding("region_mixed", "GAMMA", side="n/a")]))


def test_zone_not_applicable_is_na_only(vocab: Vocabulary) -> None:
    schema = _schema(vocab, "region_right")

    assert _valid(schema, _output([_finding("region_right", "BETA", zone="n/a")]))
    assert not _valid(schema, _output([_finding("region_right", "BETA", zone="upper")]))


def test_severity_is_not_asked(vocab: Vocabulary) -> None:
    """D13: no severity scale is approved; code sets n/a (decision 0004 amendment
    2026-11-20)."""
    schema = _schema(vocab, "region_right")
    branches = schema["properties"]["findings"]["items"]["anyOf"]

    assert all("severity" not in b["properties"] for b in branches)
    assert _valid(schema, _output([_finding("region_right", "ALPHA", zone="upper")]))


@pytest.mark.parametrize("field", ["region", "concept", "assertion", "side", "zone"])
def test_finding_fields_are_required(vocab: Vocabulary, field: str) -> None:
    finding = _finding("region_right", "ALPHA", zone="upper")
    del finding[field]

    assert not _valid(_schema(vocab, "region_right"), _output([finding]))


def test_other_side_is_optional_and_within_region_sides(vocab: Vocabulary) -> None:
    schema = _schema(vocab, "region_mixed")

    assert _valid(schema, _output([_other("region_mixed")]))
    assert _valid(schema, _output([_other("region_mixed", side="bilateral")]))
    assert not _valid(schema, _output([_other("region_mixed", side="midline")]))


def test_other_side_required_when_file_says_not_optional() -> None:
    data = yaml.safe_load(VALID_MINIMAL.read_text(encoding="utf-8"))
    (other,) = [c for c in data["concepts"] if c["id"] == "OTHER"]
    other["constraints"]["side_optional"] = False
    schema = Vocabulary(data).region_output_schema(["region_mixed"])

    assert not _valid(schema, _output([_other("region_mixed")]))
    assert _valid(schema, _output([_other("region_mixed", side="left")]))


@pytest.mark.parametrize("field", ["region", "other_text", "assertion"])
def test_other_fields_are_required(vocab: Vocabulary, field: str) -> None:
    other = _other("region_right")
    del other[field]

    assert not _valid(_schema(vocab, "region_right"), _output([other]))


def test_other_has_no_zone_or_severity(vocab: Vocabulary) -> None:
    schema = _schema(vocab, "region_right")

    assert not _valid(schema, _output([_other("region_right", zone="n/a")]))
    assert not _valid(schema, _output([_other("region_right", severity="n/a")]))


# ---------------------------------------------------------------------------
# merged regions: per-(region, concept) branches over the union
# ---------------------------------------------------------------------------


def test_merged_schema_accepts_each_regions_concepts(vocab: Vocabulary) -> None:
    schema = _schema(vocab, "region_right", "region_mixed")
    findings = [
        _finding("region_right", "ALPHA", zone="upper"),
        _finding("region_mixed", "DELTA", side="bilateral"),
        _finding("region_mixed", "GAMMA", side="bilateral"),
        _other("region_right"),
        _other("region_mixed"),
    ]
    yes_no = [_answer("region_right", "ALPHA"), _answer("region_mixed", "GAMMA")]

    assert _valid(schema, _output(findings, yes_no))


def test_merged_schema_rejects_concept_in_region_that_does_not_ask_it(
    vocab: Vocabulary,
) -> None:
    schema = _schema(vocab, "region_right", "region_mixed")

    assert not _valid(schema, _output([_finding("region_mixed", "ALPHA", zone="upper")]))
    assert not _valid(schema, _output([_finding("region_right", "DELTA", side="left")]))


def test_merged_schema_rejects_region_outside_covers(vocab: Vocabulary) -> None:
    schema = _schema(vocab, "region_right", "region_mixed")

    assert not _valid(schema, _output([_finding("region_left", "BETA", side="left")]))
    assert not _valid(schema, _output([_other("region_none")]))


def test_merged_schema_side_follows_the_items_region(vocab: Vocabulary) -> None:
    """Merged lungs: bilateral is two entries (right, left), merged later by R6."""
    schema = _schema(vocab, "region_right", "region_left")

    right = _finding("region_right", "BETA", side="right")
    left = _finding("region_left", "BETA", side="left")
    assert _valid(schema, _output([right, left]))
    assert not _valid(schema, _output([_finding("region_right", "BETA", side="bilateral")]))
    assert not _valid(schema, _output([_finding("region_right", "BETA", side="left")]))


# ---------------------------------------------------------------------------
# side-crop variant
# ---------------------------------------------------------------------------


def test_side_crop_restricts_side_to_crop_side(vocab: Vocabulary) -> None:
    schema = _schema(vocab, "region_mixed", crop_side=Side.LEFT)

    assert _valid(schema, _output([_finding("region_mixed", "GAMMA", side="left")]))
    assert _valid(schema, _output([_finding("region_mixed", "DELTA", side="left")]))
    for side in ["right", "bilateral"]:
        assert not _valid(schema, _output([_finding("region_mixed", "GAMMA", side=side)]))
        assert not _valid(schema, _output([_other("region_mixed", side=side)]))


def test_side_crop_matching_single_side_region(vocab: Vocabulary) -> None:
    full = vocab.region_output_schema(["region_right"])
    crop = vocab.region_output_schema(["region_right"], crop_side=Side.RIGHT)

    assert crop == full


def test_side_crop_not_allowed_in_region_is_rejected(vocab: Vocabulary) -> None:
    with pytest.raises(ValueError, match="region_left"):
        vocab.region_output_schema(["region_left"], crop_side=Side.RIGHT)


def test_side_crop_must_be_allowed_in_every_covered_region(vocab: Vocabulary) -> None:
    with pytest.raises(ValueError, match="region_right"):
        vocab.region_output_schema(["region_right", "region_left"], crop_side=Side.LEFT)


def test_side_crop_leaving_a_concept_without_side_is_rejected(vocab: Vocabulary) -> None:
    # DELTA's sides are [left, bilateral]; a right crop of region_mixed leaves it none.
    with pytest.raises(ValueError, match="DELTA"):
        vocab.region_output_schema(["region_mixed"], crop_side=Side.RIGHT)


@pytest.mark.parametrize(
    ("region", "side"),
    [("region_none", Side.NA), ("region_mixed", Side.BILATERAL), ("region_mixed", Side.MIDLINE)],
)
def test_crop_side_must_be_right_or_left(vocab: Vocabulary, region: str, side: Side) -> None:
    with pytest.raises(ValueError, match="right or left"):
        vocab.region_output_schema([region], crop_side=side)
