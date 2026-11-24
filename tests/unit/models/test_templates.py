"""Prompt template sets (spec v0.7 §3.2, §9.4, §12.3; decisions 0016, 0017). Prompt text lives
in a template-set file, never in code. A template has a system and a user part; shared
fragments are inserted by name (`{@name}`); a stricter retry `<id>:strict` is its base
template with the `strict_retry` fragment before the user part; a tool ID (the second read)
has no prompt. The placeholder set for smoke tests is refused unless a caller explicitly
allows it, so it can never reach an experiment."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.models import TemplateError, load_template_set
from chestxpg.validation import (
    DEFAULT_ARM_TEMPLATE_MANIFEST,
    DEFAULT_TEMPLATE_MANIFEST,
    load_arm_template_ids,
    load_template_ids,
)
from tests.conftest import REPO_ROOT

PLACEHOLDER_SET = REPO_ROOT / "config" / "templates" / "smoke_placeholder.yaml"


def template_file(
    path: Path, templates: dict[str, Any], status: str = "draft", **sections: Any
) -> Path:
    content = {"id": "fixture-set", "status": status, "templates": templates, **sections}
    path.write_text(yaml.safe_dump(content), encoding="utf-8")
    return path


def _hash(system: str | None, user: str, fragments: dict[str, str] | None = None) -> str:
    content = {"system": system, "user": user, "fragments": fragments or {}}
    parts = json.dumps(content, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(parts.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# the placeholder set
# ---------------------------------------------------------------------------


def test_the_placeholder_set_is_refused_by_default() -> None:
    with pytest.raises(TemplateError, match="placeholder"):
        load_template_set(PLACEHOLDER_SET)


def test_the_placeholder_set_loads_when_a_smoke_test_allows_it() -> None:
    templates = load_template_set(PLACEHOLDER_SET, allow_placeholder=True)

    assert templates.status == "placeholder"
    assert templates.sha256 == hashlib.sha256(PLACEHOLDER_SET.read_bytes()).hexdigest()


def test_the_placeholder_set_covers_every_template_the_seed_and_arm_a_use() -> None:
    templates = load_template_set(PLACEHOLDER_SET, allow_placeholder=True)
    graph_ids = load_template_ids(REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST)
    arm_ids = load_arm_template_ids(REPO_ROOT / DEFAULT_ARM_TEMPLATE_MANIFEST)

    # arm B is not in the smoke tests: its templates are only in its own set (decision 0021)
    arm_a = {i for i in arm_ids.active if not i.startswith("arm_b_")}
    for template_id in sorted(graph_ids | arm_a):
        if not templates.is_tool(template_id):
            templates.template(template_id)  # raises if not covered


# ---------------------------------------------------------------------------
# finding a template
# ---------------------------------------------------------------------------


def test_an_exact_id_wins_over_a_family_pattern(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(tmp_path / "t.yaml", {"zoom:*": "family", "zoom:PNEUMOTHORAX": "exact"})
    )

    assert templates.template("zoom:PNEUMOTHORAX").user == "exact"
    assert templates.template("zoom:PLEURAL_EFFUSION").user == "family"


def test_the_longest_matching_pattern_wins(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(
            tmp_path / "t.yaml",
            {"assess_region:*": "any", "assess_region:*:crop_*": "crop"},
        )
    )

    assert templates.template("assess_region:lung_left:crop_left").user == "crop"
    assert templates.template("assess_region:heart").user == "any"


def test_a_pattern_may_hold_several_wildcards(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(
            tmp_path / "t.yaml", {"assess_region:*": "one", "assess_region:*+*": "merged"}
        )
    )

    assert templates.template("assess_region:lung_right+lung_left").user == "merged"
    assert templates.template("assess_region:pleura+lung_right+lung_left").user == "merged"
    assert templates.template("assess_region:pleura").user == "one"


def test_an_id_no_template_covers_is_an_error(tmp_path: Path) -> None:
    templates = load_template_set(template_file(tmp_path / "t.yaml", {"zoom:*": "z"}))

    with pytest.raises(TemplateError, match="quality_v1"):
        templates.template("quality_v1")


# ---------------------------------------------------------------------------
# parts, fragments, the stricter retry, tools and parameters
# ---------------------------------------------------------------------------


def test_a_template_has_a_system_and_a_user_part(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(
            tmp_path / "t.yaml",
            {"quality_v1": {"system": "You review.", "user": "Q {region_list}"}, "zoom:*": "Z"},
        )
    )

    quality = templates.template("quality_v1")
    assert (quality.system, quality.user, quality.fields) == (
        "You review.",
        "Q {region_list}",
        frozenset({"region_list"}),
    )
    assert templates.template("zoom:X").system is None  # a string is the user part alone


def test_a_template_is_hashed_over_both_parts_and_the_fragments(tmp_path: Path) -> None:
    """The builders render the set's fragments into prompts (line formats, optional
    blocks), so the logged hash covers them (decision 0017 amendment 2026-11-10)."""
    templates = load_template_set(
        template_file(tmp_path / "t.yaml", {"quality_v1": {"system": "S", "user": "Q"}, "z": "Z"})
    )

    assert templates.template("quality_v1").sha256 == _hash("S", "Q")
    assert templates.template("z").sha256 == _hash(None, "Z")


def test_a_changed_fragment_changes_every_template_s_hash(tmp_path: Path) -> None:
    def hashes(line: str) -> list[str]:
        path = template_file(
            tmp_path / f"{len(line)}.yaml", {"a": "A", "b": "B {x}"}, fragments={"line": line}
        )
        templates = load_template_set(path)
        return [templates.template(key).sha256 for key in ("a", "b")]

    assert set(hashes("{x}: one")).isdisjoint(hashes("{x}: other"))


def test_fragments_are_inserted_by_name(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(
            tmp_path / "t.yaml",
            {"zoom:*": {"system": "{@role}", "user": "Ask.\n{@codes}\nSchema: {output_schema}"}},
            fragments={"role": "You read images.", "codes": "Codes: {concept_id}."},
        )
    )

    zoom = templates.template("zoom:X")
    assert zoom.system == "You read images."
    assert zoom.user == "Ask.\nCodes: {concept_id}.\nSchema: {output_schema}"
    assert zoom.fields == frozenset({"concept_id", "output_schema"})


def test_an_unknown_fragment_is_an_error(tmp_path: Path) -> None:
    path = template_file(tmp_path / "t.yaml", {"zoom:*": "{@missing}"}, fragments={"a": "b"})

    with pytest.raises(TemplateError, match="missing"):
        load_template_set(path)


def test_a_fragment_cannot_insert_another_fragment(tmp_path: Path) -> None:
    path = template_file(tmp_path / "t.yaml", {"z": "{@a}"}, fragments={"a": "{@b}", "b": "c"})

    with pytest.raises(TemplateError, match="fragment"):
        load_template_set(path)


def test_a_fragment_is_rendered_with_its_fields(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(tmp_path / "t.yaml", {"z": "Z"}, fragments={"line": "{a}: {b}"})
    )

    assert templates.fragment("line", {"a": "X", "b": "Y"}) == "X: Y"
    with pytest.raises(TemplateError, match="nope"):
        templates.fragment("nope")
    with pytest.raises(TemplateError, match="b"):
        templates.fragment("line", {"a": "X"})


def test_a_strict_retry_is_its_base_template_after_the_strict_fragment(tmp_path: Path) -> None:
    """§2.4 of the template design: the base text, with the strict block before the user
    part, for every ASSESS_REGION ID; the previous reply is not shown."""
    templates = load_template_set(
        template_file(
            tmp_path / "t.yaml",
            {"assess_region:*": {"system": "S", "user": "Read {region_display}."}},
            fragments={"strict_retry": "Reply with JSON only."},
        )
    )

    strict = templates.template("assess_region:heart:strict")
    assert strict.system == "S"
    assert strict.user == "Reply with JSON only.\n\nRead {region_display}."
    assert strict.sha256 == _hash("S", strict.user, {"strict_retry": "Reply with JSON only."})


def test_a_strict_template_of_its_own_wins(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(
            tmp_path / "t.yaml",
            {"assess_region:*": "base", "assess_region:*:strict": "own strict"},
            fragments={"strict_retry": "S"},
        )
    )

    assert templates.template("assess_region:heart:strict").user == "own strict"


def test_a_strict_retry_without_the_strict_fragment_is_an_error(tmp_path: Path) -> None:
    templates = load_template_set(template_file(tmp_path / "t.yaml", {"assess_region:*": "b"}))

    with pytest.raises(TemplateError, match="strict_retry"):
        templates.template("assess_region:heart:strict")


def test_a_tool_has_no_prompt(tmp_path: Path) -> None:
    """§10 of the template design: second_read_v1 names the classifier, not a prompt."""
    templates = load_template_set(
        template_file(tmp_path / "t.yaml", {"z": "Z"}, tools={"second_read_v1": "classifier"})
    )

    assert templates.is_tool("second_read_v1")
    assert templates.tools == {"second_read_v1": "classifier"}
    with pytest.raises(TemplateError, match="tool"):
        templates.template("second_read_v1")


def test_a_set_with_parameters_is_refused(tmp_path: Path) -> None:
    """`parameters` held only the writer's region order (T3), which spec v0.7.3 §2.1 moves
    into code: a set that still has it says so rather than being read without it."""
    path = template_file(tmp_path / "t.yaml", {"z": "Z"}, parameters={"order": ["a", "b"]})

    with pytest.raises(TemplateError, match=r"parameters.*in code"):
        load_template_set(path)


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------


def test_a_template_is_rendered_from_the_fields_given(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(
            tmp_path / "t.yaml",
            {"assess_region:*": {"system": "S", "user": "Ask {finding_concepts}; {other}."}},
        )
    )

    rendered = templates.render(
        "assess_region:heart", {"finding_concepts": "A, B", "other": "x", "unused": "y"}
    )

    assert (rendered.system, rendered.user) == ("S", "Ask A, B; x.")
    assert rendered.template_sha256 == templates.template("assess_region:heart").sha256


def test_a_field_the_request_does_not_give_is_an_error(tmp_path: Path) -> None:
    templates = load_template_set(
        template_file(tmp_path / "t.yaml", {"assess_region:*": "Reference report: {reference}"})
    )

    with pytest.raises(TemplateError, match="reference"):
        templates.render("assess_region:heart", {"finding_concepts": "A"})


def test_an_empty_field_leaves_no_run_of_blank_lines(tmp_path: Path) -> None:
    """An optional block (the quality note) that is empty leaves one paragraph break."""
    templates = load_template_set(
        template_file(tmp_path / "t.yaml", {"z": "First.\n\n{note}\n\nSecond."})
    )

    assert templates.render("z", {"note": ""}).user == "First.\n\nSecond."
    assert templates.render("z", {"note": "Note."}).user == "First.\n\nNote.\n\nSecond."


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ({"id": "x", "status": "final", "templates": {"a": "b"}}, "status"),
        ({"id": "x", "status": "draft", "templates": {}}, "templates"),
        ({"id": "x", "status": "draft", "templates": {"a": 7}}, "templates"),
        ({"id": "x", "status": "draft", "templates": {"a": {"system": "s"}}}, "user"),
        ({"id": "x", "status": "draft", "templates": {"a": {"user": "u", "x": "y"}}}, "a"),
        ({"status": "draft", "templates": {"a": "b"}}, "id"),
        ({"id": "x", "status": "draft", "templates": {"a": "unclosed {field"}}, "a"),
        ({"id": "x", "status": "draft", "templates": {"a": "b"}, "fragments": {"f": 3}}, "f"),
        ({"id": "x", "status": "draft", "templates": {"a": "b"}, "tools": {"a": "c"}}, "a"),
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


# ---------------------------------------------------------------------------
# a set that extends another, and set options (decision 0020)
# ---------------------------------------------------------------------------


def _base(folder: Path) -> Path:
    return template_file(
        folder / "base.yaml",
        {"a": "A {@frag}", "b": {"system": "S", "user": "B {@frag}"}},
        fragments={"frag": "base fragment", "strict_retry": "STRICT"},
        tools={"second_read_v1": "classifier"},
    )


def _variant(folder: Path, **sections: Any) -> Path:
    content = {"id": "variant", "status": "draft", "extends": "base.yaml", **sections}
    path = folder / "variant.yaml"
    path.write_text(yaml.safe_dump(content), encoding="utf-8")
    return path


def test_a_variant_overrides_the_base_s_templates_and_fragments(tmp_path: Path) -> None:
    _base(tmp_path)
    variant = load_template_set(
        _variant(tmp_path, templates={"a": "A2 {@frag}"}, fragments={"frag": "variant fragment"})
    )

    assert (variant.id, variant.status) == ("variant", "draft")
    assert variant.template("a").user == "A2 variant fragment"
    # a base template expands with the variant's fragments
    assert (variant.template("b").system, variant.template("b").user) == ("S", "B variant fragment")
    assert variant.template("a:strict").user.startswith("STRICT")
    assert variant.tools == {"second_read_v1": "classifier"}


def test_a_variant_s_hash_covers_its_base(tmp_path: Path) -> None:
    base = _base(tmp_path)
    variant = _variant(tmp_path, templates={"a": "A2"})
    before = load_template_set(variant).sha256

    base.write_text(base.read_text(encoding="utf-8").replace("base fragment", "changed"), "utf-8")

    assert load_template_set(variant).sha256 != before


@pytest.mark.parametrize(
    ("extends", "message"),
    [("missing.yaml", "cannot be read"), ("variant.yaml", "extends"), ("../base.yaml", "extends")],
)
def test_a_bad_base_is_refused(tmp_path: Path, extends: str, message: str) -> None:
    _base(tmp_path)
    path = _variant(tmp_path, templates={"a": "A2"})
    content = yaml.safe_load(path.read_text(encoding="utf-8")) | {"extends": extends}
    path.write_text(yaml.safe_dump(content), encoding="utf-8")

    with pytest.raises(TemplateError, match=message):
        load_template_set(path)


def test_options_default_to_off_and_change_the_template_hash(tmp_path: Path) -> None:
    plain = load_template_set(template_file(tmp_path / "p.yaml", {"z": "Z"}))
    described = load_template_set(
        template_file(tmp_path / "d.yaml", {"z": "Z"}, options={"region_description": True})
    )

    assert plain.options.region_description is False
    assert plain.options.region_findings_without_yes_no is False
    assert described.options.region_description is True
    assert described.template("z").sha256 != plain.template("z").sha256
    assert plain.template("z").sha256 == _hash(None, "Z")  # no option: the hash is unchanged


@pytest.mark.parametrize("options", [{"unknown": True}, {"region_description": "yes"}, ["x"]])
def test_an_unknown_or_invalid_option_is_refused(tmp_path: Path, options: Any) -> None:
    with pytest.raises(TemplateError, match="options"):
        load_template_set(template_file(tmp_path / "t.yaml", {"z": "Z"}, options=options))


def test_the_named_sets_are_v0_to_v5() -> None:
    from chestxpg.models import TEMPLATE_SET_NAMES, named_template_set

    folder = REPO_ROOT / "config" / "templates"

    assert TEMPLATE_SET_NAMES["V0"] == "templates_v0.1.yaml"  # the draft set itself
    assert list(TEMPLATE_SET_NAMES) == ["V0", "V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "V9"]
    assert TEMPLATE_SET_NAMES["V4"] == "region_v4.yaml"
    for name in TEMPLATE_SET_NAMES:
        assert load_template_set(named_template_set(name, folder)).status == "draft"
    with pytest.raises(TemplateError, match="V10"):
        named_template_set("V10", folder)
