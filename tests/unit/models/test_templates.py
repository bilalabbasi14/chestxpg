"""Prompt template sets (spec v0.7 §3.2, §9.4, §12.3; decision 0016). Prompt text lives in a
template-set file, never in code; a backend renders the template named by the request's ID
with fields taken from that request only. The placeholder set for smoke tests is refused
unless a caller explicitly allows it, so it can never reach an experiment."""

import hashlib
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.backends.types import DecodingParams, VLMRequest
from chestxpg.models import TemplateError, load_template_set
from chestxpg.models.fields import vlm_fields
from chestxpg.validation import DEFAULT_TEMPLATE_MANIFEST, load_template_ids
from tests.conftest import REPO_ROOT

PLACEHOLDER_SET = REPO_ROOT / "config" / "templates" / "smoke_placeholder.yaml"


def template_file(path: Path, templates: dict[str, str], status: str = "draft") -> Path:
    path.write_text(
        yaml.safe_dump({"id": "fixture-set", "status": status, "templates": templates}),
        encoding="utf-8",
    )
    return path


def test_the_placeholder_set_is_refused_by_default() -> None:
    with pytest.raises(TemplateError, match="placeholder"):
        load_template_set(PLACEHOLDER_SET)


def test_the_placeholder_set_loads_when_a_smoke_test_allows_it() -> None:
    templates = load_template_set(PLACEHOLDER_SET, allow_placeholder=True)

    assert templates.status == "placeholder"
    assert templates.sha256 == hashlib.sha256(PLACEHOLDER_SET.read_bytes()).hexdigest()


def test_the_placeholder_set_covers_every_template_the_seed_and_arm_a_use() -> None:
    from chestxpg.arms import ARM_A_TEMPLATE_ID

    templates = load_template_set(PLACEHOLDER_SET, allow_placeholder=True)
    manifest = sorted(load_template_ids(REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST))

    for template_id in [*manifest, ARM_A_TEMPLATE_ID]:
        templates.template(template_id)  # raises if not covered


def test_an_exact_id_wins_over_a_family_pattern(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(tmp_path / "t.yaml", {"zoom:*": "family", "zoom:PNEUMOTHORAX": "exact"})
    )

    assert templates.template("zoom:PNEUMOTHORAX").text == "exact"
    assert templates.template("zoom:PLEURAL_EFFUSION").text == "family"


def test_the_longest_matching_pattern_wins(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(
            tmp_path / "t.yaml",
            {"assess_region:*": "any", "assess_region:*:strict": "strict"},
        )
    )

    assert templates.template("assess_region:heart:strict").text == "strict"
    assert templates.template("assess_region:heart").text == "any"


def test_an_id_no_template_covers_is_an_error(tmp_path: Path) -> None:
    templates = load_template_set(template_file(tmp_path / "t.yaml", {"zoom:*": "z"}))

    with pytest.raises(TemplateError, match="quality_v1"):
        templates.template("quality_v1")


def test_a_template_is_hashed_over_its_text(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(tmp_path / "t.yaml", {"quality_v1": "Q {quality_flags}"})
    )

    assert (
        templates.template("quality_v1").sha256 == hashlib.sha256(b"Q {quality_flags}").hexdigest()
    )


def _request(**changes: Any) -> VLMRequest:
    fields: dict[str, Any] = {
        "call_id": "c1",
        "template_id": "assess_region:heart",
        "image_ref": "f" * 64,
        "finding_concepts": ["CARDIOMEGALY", "OTHER"],
        "yes_no_concepts": ["CARDIOMEGALY"],
        "output_schema_id": "region_findings_v2:heart",
        "output_schema": {"type": "object"},
        "quality_flags": ["heart"],
        "decoding": DecodingParams(temperature=0),
    }
    return VLMRequest(**(fields | changes))


def test_a_template_is_rendered_from_the_request_s_fields(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(
            tmp_path / "t.yaml",
            {
                "assess_region:*": (
                    "Input {image_input}. Ask {finding_concepts}; yes/no {yes_no_concepts}."
                )
            },
        )
    )

    rendered = templates.render("assess_region:heart", vlm_fields(_request()))

    assert (
        rendered.text == 'Input full_image. Ask ["CARDIOMEGALY", "OTHER"]; yes/no ["CARDIOMEGALY"].'
    )
    assert rendered.template_sha256 == templates.template("assess_region:heart").sha256


def test_the_request_s_fields_are_all_a_template_can_use() -> None:
    """§4.2: a model sees only what the request carries; the call and image IDs are not
    content."""
    assert set(vlm_fields(_request(crop="crop:left"))) == {
        "image_input",
        "finding_concepts",
        "yes_no_concepts",
        "output_schema_id",
        "output_schema",
        "quality_flags",
    }
    assert vlm_fields(_request(crop="crop:left"))["image_input"] == "crop:left"


def test_a_field_the_request_does_not_give_is_an_error(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(tmp_path / "t.yaml", {"assess_region:*": "Reference report: {reference}"})
    )

    with pytest.raises(TemplateError, match="reference"):
        templates.render("assess_region:heart", vlm_fields(_request()))


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ({"id": "x", "status": "final", "templates": {"a": "b"}}, "status"),
        ({"id": "x", "status": "draft", "templates": {}}, "templates"),
        ({"id": "x", "status": "draft", "templates": {"a": 7}}, "templates"),
        ({"status": "draft", "templates": {"a": "b"}}, "id"),
        ({"id": "x", "status": "draft", "templates": {"a": "unclosed {field"}}, "a"),
    ],
)
def test_an_unusable_template_set_is_refused(
    tmp_path: Path, content: dict[str, Any], message: str
) -> None:
    path = tmp_path / "t.yaml"
    path.write_text(yaml.safe_dump(content), encoding="utf-8")

    with pytest.raises(TemplateError, match=message):
        load_template_set(path)


def test_a_missing_set_is_named_without_its_path(tmp_path: Path) -> None:
    with pytest.raises(TemplateError, match="cannot be read") as caught:
        load_template_set(tmp_path / "missing.yaml")

    assert str(tmp_path) not in str(caught.value)
