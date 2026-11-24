"""Template manifests and loaders (spec §3.2, §3.4 B7; decision 0009 amendment, decisions 0012,
0017): the graph template manifest B7 checks, and the arm template manifest."""

from pathlib import Path

import pytest

from chestxpg.executor import _decide
from chestxpg.executor.runners import _config
from chestxpg.validation import (
    DEFAULT_ARM_TEMPLATE_MANIFEST,
    DEFAULT_TEMPLATE_MANIFEST,
    TemplateManifestError,
    load_arm_template_ids,
    load_template_ids,
)
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH

MANIFEST = REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST


def _manifest(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "templates.txt"
    path.write_bytes(text.encode("utf-8"))
    return path


# ---------------------------------------------------------------------------
# loader
# ---------------------------------------------------------------------------


def test_loader_reads_one_id_per_line_and_skips_comments_and_blanks(tmp_path: Path) -> None:
    path = _manifest(tmp_path, "# header\n\nassess_region:heart\n  zoom:X  \n# tail\n")

    assert load_template_ids(path) == frozenset({"assess_region:heart", "zoom:X"})


def test_default_manifest_is_next_to_the_graph_registry() -> None:
    assert Path("graphs") / "templates.txt" == DEFAULT_TEMPLATE_MANIFEST


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("zoom:X\nzoom:X\n", "line 2: duplicate template ID 'zoom:X'"),
        ("zoom:X probe:X\n", "line 1: whitespace inside a template ID"),
        ("# only a comment\n", "no template IDs"),
    ],
    ids=["duplicate", "two-on-a-line", "empty"],
)
def test_loader_rejects_malformed_manifests(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(TemplateManifestError, match=message):
        load_template_ids(_manifest(tmp_path, text))


def test_unreadable_manifest_is_a_manifest_error(tmp_path: Path) -> None:
    with pytest.raises(TemplateManifestError, match="cannot read"):
        load_template_ids(tmp_path / "missing.txt")


# ---------------------------------------------------------------------------
# the committed manifest (0009 amendment naming convention, approved list)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def real_vocab() -> Vocabulary:
    return load_vocabulary(SPEC_VOCAB_PATH)


def _expected(vocab: Vocabulary) -> set[str]:
    regions = vocab.region_ids()
    assess = {f"assess_region:{r}" for r in regions}
    assess |= {"assess_region:lung_right+lung_left", "assess_region:pleura+lung_right+lung_left"}
    assess |= {
        "assess_region:lung_right:crop_right",
        "assess_region:lung_left:crop_left",
        "assess_region:pleura:crop_right",
        "assess_region:pleura:crop_left",
    }
    asked = {
        c
        for r in ("lung_right", "lung_left", "pleura")
        for c in vocab.question_set(r).finding_concepts
        if c in vocab.active_concept_ids()
    }
    return (
        assess
        | {t + _config.STRICT_SUFFIX for t in assess}
        | {_config.ZOOM_TEMPLATE_PREFIX + c for c in asked}
        | {_config.PROBE_TEMPLATE_PREFIX + c for c in vocab.active_concept_ids()}
        | {
            _config.QUALITY_TEMPLATE_ID,
            _decide.GUIDANCE_TEMPLATE_ID,
            _decide.CONTROLLER_TEMPLATE_ID,
            _config.SECOND_READ_TEMPLATE_ID,
        }  # no verifier or final-check template: neither makes a model call (researcher
        # decisions 2026-11-23 and 2026-11-19)
    )


@pytest.mark.integrity
def test_committed_manifest_is_the_approved_list(real_vocab: Vocabulary) -> None:
    assert load_template_ids(MANIFEST) == _expected(real_vocab)


@pytest.mark.integrity
def test_zoom_templates_cover_the_seven_lung_and_pleura_concepts_without_other() -> None:
    zooms = {t for t in load_template_ids(MANIFEST) if t.startswith("zoom:")}

    assert len(zooms) == 7
    assert "zoom:OTHER" not in zooms


@pytest.mark.integrity
def test_every_assess_template_has_a_valid_output_schema(real_vocab: Vocabulary) -> None:
    """Each assess_region ID names covers (joined by +) and an input the vocabulary accepts."""
    from chestxpg.validation import INPUT_CROP_SIDES

    for template in load_template_ids(MANIFEST):
        if not template.startswith("assess_region:") or template.endswith(":strict"):
            continue
        body = template.removeprefix("assess_region:")
        covers, _, crop = body.partition(":")
        graph_input = "full_image" if not crop else crop.replace("_", ":")
        real_vocab.region_output_schema(covers.split("+"), crop_side=INPUT_CROP_SIDES[graph_input])


# ---------------------------------------------------------------------------
# the arm template manifest (decision 0017, item 11): templates no graph may use
# ---------------------------------------------------------------------------

ARM_MANIFEST = REPO_ROOT / DEFAULT_ARM_TEMPLATE_MANIFEST


def test_the_arm_manifest_is_next_to_the_graph_template_manifest() -> None:
    assert Path("graphs") / "arm_templates.txt" == DEFAULT_ARM_TEMPLATE_MANIFEST


def test_an_arm_id_may_be_marked_provisional(tmp_path: Path) -> None:
    path = _manifest(tmp_path, "# arms\narm_a_findings_v1\n\narm_b_draft_v1  provisional\n")

    ids = load_arm_template_ids(path)

    assert ids.active == frozenset({"arm_a_findings_v1"})
    assert ids.provisional == frozenset({"arm_b_draft_v1"})
    assert ids.all == ids.active | ids.provisional


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("arm_a\narm_a provisional\n", "line 2: duplicate template ID 'arm_a'"),
        ("arm_a draft\n", "line 1: unknown marker 'draft'"),
        ("arm_a provisional extra\n", "line 1: "),
        ("# none\n", "no template IDs"),
    ],
    ids=["duplicate", "unknown-marker", "three-words", "empty"],
)
def test_a_malformed_arm_manifest_is_refused(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(TemplateManifestError, match=message):
        load_arm_template_ids(_manifest(tmp_path, text))


def test_the_arm_manifest_lists_arm_a_and_arm_b_s_ids() -> None:
    from chestxpg.arms import ARM_A_TEMPLATE_ID
    from chestxpg.arms.agent import (
        CONTROLLER_TEMPLATE,
        DRAFT_TEMPLATE,
        GUIDANCE_TEMPLATE,
        REVISE_TEMPLATE,
        ZOOM_TEMPLATE,
    )

    ids = load_arm_template_ids(ARM_MANIFEST)

    assert ARM_A_TEMPLATE_ID == "arm_a_findings_v1"
    assert ids.active == frozenset(
        {ARM_A_TEMPLATE_ID, DRAFT_TEMPLATE, GUIDANCE_TEMPLATE, CONTROLLER_TEMPLATE,
         ZOOM_TEMPLATE, REVISE_TEMPLATE}
    )  # fmt: skip
    assert ids.provisional == frozenset()


def test_no_arm_template_is_a_graph_template() -> None:
    """B7 reads the graph manifest only, so no graph node can name an arm's template."""
    assert not load_arm_template_ids(ARM_MANIFEST).all & load_template_ids(MANIFEST)
