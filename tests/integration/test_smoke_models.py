"""scripts/smoke_test_models.py on scripted backends (decision 0016): the seed graph (arm D) and
arm A on a folder of public images, then per-node parse-failure counts, calls per study,
seconds per call, what the region reads and zooms answered, and peak GPU memory. It prints
counts and timings, and report text only with --show-output. With --template-sets, arm D
runs once per named set on the same images and loaded models, and the sets are compared
(decision 0020). It refuses an output directory in the repository outside runs/, and a folder
that looks like MIMIC-CXR."""

import importlib.util
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.arms import load_single_pass_run
from chestxpg.enums import Split
from chestxpg.models import TextRole
from chestxpg.tracing import load_run
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.smoke import FINDINGS, ScriptedSmokeBackends

pytestmark = pytest.mark.integrity

VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
REVISION = "f" * 40


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "smoke_test_models", REPO_ROOT / "scripts" / "smoke_test_models.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Setup:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.repo = tmp_path / "repo"
        (self.repo / "runs").mkdir(parents=True)
        self.images = tmp_path / "public-images"
        self.images.mkdir()
        for n in range(2):
            (self.images / f"image{n}.png").write_bytes(f"synthetic image {n}".encode())
        self.config = tmp_path / "models.yaml"
        vlm = {
            "family": "qwen2.5-vl",
            "model_id": "Qwen/Qwen2.5-VL-7B-Instruct",
            "revision": REVISION,
        }
        roles = {role.value: "vlm" for role in TextRole}
        self.config.write_text(yaml.safe_dump({"vlm": vlm, "roles": roles}), encoding="utf-8")
        self.unparsable: frozenset[str] = frozenset()
        self.quality: dict[str, Any] | None = None
        self.given: dict[str, Any] = {}
        self.built = 0

    def factory(
        self, config: Any, templates: Any, images: Any, vocabulary: Any
    ) -> ScriptedSmokeBackends:
        self.given = {"config": config, "templates": templates, "vocabulary": vocabulary}
        self.built += 1
        return ScriptedSmokeBackends(
            VOCAB, unparsable=self.unparsable, templates=templates, quality=self.quality
        )

    def args(self, out: Path, *extra: str) -> list[str]:
        return [
            "--images",
            str(self.images),
            "--config",
            str(self.config),
            "--out",
            str(out),
            *extra,
        ]

    def main(self, args: list[str], *, stubs: bool = True) -> int:
        script = _script()
        script.REPO_ROOT = self.repo
        if stubs:
            script.BACKEND_FACTORY = self.factory
        code: int = script.main(args)
        return code


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path)


def _runs(out: Path, arm: str) -> list[Path]:
    return sorted(p for p in out.iterdir() if p.name.startswith(f"smoke-{arm}-"))


def test_the_seed_graph_and_arm_a_run_on_every_image(setup: Setup) -> None:
    out = setup.tmp / "out"

    assert setup.main(setup.args(out)) == 0

    (graph_run,) = _runs(out, "D")
    (single_pass,) = _runs(out, "A")
    assert len(load_run(graph_run).studies) == 2
    assert [s.findings for s in load_single_pass_run(single_pass).studies] == [FINDINGS] * 2


def test_the_runs_are_marked_smoke_tests_with_their_backends(setup: Setup) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    graph_manifest = load_run(_runs(out, "D")[0]).manifest
    single_manifest = load_single_pass_run(_runs(out, "A")[0]).manifest

    for config in (graph_manifest.config, single_manifest.config):
        assert config["smoke_test"] is True
        assert config["backend_kind"] == "scripted"
        assert config["models"] == {
            "vlm": {
                "model_id": "fake-model",
                "image_processor": {"class": "FakeImageProcessor", "settings": {}},
            }
        }


def test_the_runs_and_every_record_use_the_smoke_split(setup: Setup) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    graph = load_run(_runs(out, "D")[0])
    single = load_single_pass_run(_runs(out, "A")[0])

    assert graph.manifest.split is single.manifest.split is Split.SMOKE
    splits = {r.split for r in [*graph.calls, *graph.studies, *single.calls, *single.studies]}
    assert splits == {Split.SMOKE}


def test_the_script_prints_counts_and_timings_only(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.main(setup.args(setup.tmp / "out"))

    text = capsys.readouterr().out
    assert "PLACEHOLDER TEMPLATES" in text and "SIMULATED" in text
    assert "images: 2" in text
    assert "image processor: FakeImageProcessor" in text
    assert "arm D (seed graph): studies 2" in text
    assert "parse failures per node: none" in text
    assert "calls per study:" in text and "seconds per call:" in text
    assert "arm A (single pass): studies 2" in text
    assert "peak GPU memory: not available" in text
    assert FINDINGS not in text and "No cardiomegaly" not in text
    assert str(setup.tmp) not in text


def test_parse_failures_are_counted_per_node(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.unparsable = frozenset({"assess_region:heart"})
    out = setup.tmp / "out"

    assert setup.main(setup.args(out)) == 0

    calls = load_run(_runs(out, "D")[0]).calls
    counts = Counter(c.node_id for c in calls if c.status.value == "parse_fail")
    assert counts == {"assess_heart": 4}  # two images, one call and one stricter retry each
    assert "parse failures per node: assess_heart 4" in capsys.readouterr().out


def test_show_output_prints_the_reports(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    setup.main(setup.args(setup.tmp / "out", "--show-output"))

    text = capsys.readouterr().out
    assert FINDINGS in text and "No cardiomegaly" in text


def test_shown_reports_and_texts_name_each_image_by_its_file(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    """Images are run in file-hash order, which no reader can map back to a file: each report
    and arm A text is printed under its file name (its path in the folder), in name order."""
    (setup.images / "more").mkdir()
    (setup.images / "more" / "a.png").write_bytes(b"synthetic image in a subfolder")
    setup.main(setup.args(setup.tmp / "out", "--show-output"))

    lines = capsys.readouterr().out.splitlines()
    shown = ["image0.png", "image1.png", "more/a.png"]
    assert [line.split()[0] for line in lines if " report: " in line] == shown
    assert [line.split()[0] for line in lines if " findings: " in line] == shown
    assert not [line for line in lines if re.match(r"\s*image \d+ (report|findings):", line)]


def test_shown_text_the_console_cannot_encode_is_escaped(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Windows console (cp1252) cannot print every character a model writes."""
    import io

    from chestxpg.backends.scripted import ScriptedFreeTextVLM

    console = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", console)
    script = _script()
    script.REPO_ROOT = setup.repo

    def factory(config: Any, templates: Any, images: Any, vocabulary: Any) -> ScriptedSmokeBackends:
        backends = ScriptedSmokeBackends(VOCAB)
        backends.free_text = ScriptedFreeTextVLM(["Lungs clear → 中"])
        return backends

    script.BACKEND_FACTORY = factory

    assert script.main(setup.args(setup.tmp / "out", "--arms", "A", "--show-output")) == 0
    console.flush()
    assert rb"\u2192" in console.buffer.getvalue()  # type: ignore[attr-defined]


def test_one_arm_can_be_run_alone(setup: Setup) -> None:
    out = setup.tmp / "out"

    assert setup.main(setup.args(out, "--arms", "A")) == 0
    assert _runs(out, "D") == [] and len(_runs(out, "A")) == 1


def test_runs_may_go_under_the_repository_s_ignored_runs_directory(setup: Setup) -> None:
    assert setup.main(setup.args(setup.repo / "runs" / "smoke")) == 0


@pytest.mark.parametrize("inside", ["out", "docs/out", "."])
def test_other_directories_in_the_repository_are_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str], inside: str
) -> None:
    assert setup.main(setup.args(setup.repo / inside)) == 2
    assert "repository" in capsys.readouterr().err
    assert sorted(p.name for p in setup.repo.iterdir()) == ["runs"]


@pytest.mark.parametrize(
    "path",
    ["files/p10/p10000032/s50414267/abc.jpg", "mimic-cxr-jpg/x.png", "MIMIC/a.png"],
)
def test_a_folder_that_looks_like_mimic_cxr_is_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str], path: str
) -> None:
    image = setup.images / path
    image.parent.mkdir(parents=True)
    image.write_bytes(b"x")

    assert setup.main(setup.args(setup.tmp / "out")) == 2
    assert "MIMIC" in capsys.readouterr().err
    assert not (setup.tmp / "out").exists()


def test_the_placeholder_templates_are_the_default(setup: Setup) -> None:
    script = _script()

    assert script.DEFAULT_TEMPLATES == REPO_ROOT / "config" / "templates" / "smoke_placeholder.yaml"


def test_the_draft_template_set_can_be_chosen(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    """Decision 0017 item 13: the placeholder set stays the default; the draft set is run
    with --templates and is not refused as a placeholder."""
    script = _script()
    draft = script.DRAFT_TEMPLATES

    assert draft == REPO_ROOT / "config" / "templates" / "templates_v0.1.yaml"
    assert setup.main(setup.args(setup.tmp / "out", "--templates", str(draft))) == 0
    assert setup.given["templates"].status == "draft"
    assert "PLACEHOLDER" not in capsys.readouterr().out


def test_the_backends_get_the_run_s_vocabulary(setup: Setup) -> None:
    assert setup.main(setup.args(setup.tmp / "out")) == 0

    assert setup.given["vocabulary"].sha256 == VOCAB.sha256


def test_an_invalid_model_config_is_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.config.write_text(yaml.safe_dump({"vlm": {"family": "llava"}}), encoding="utf-8")

    assert setup.main(setup.args(setup.tmp / "out")) == 2
    assert "family" in capsys.readouterr().err


def _installed() -> bool:
    return all(importlib.util.find_spec(m) is not None for m in ("torch", "transformers", "PIL"))


@pytest.mark.skipif(_installed(), reason="the models extra is installed")
def test_without_the_models_extra_the_script_says_how_to_install_it(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    out = setup.tmp / "out"

    assert setup.main(setup.args(out), stubs=False) == 2
    assert "--extra models" in capsys.readouterr().err
    assert not out.exists()


# ---------------------------------------------------------------------------
# what the region reads answered, and several template sets (decision 0020)
# ---------------------------------------------------------------------------


def _row(text: str, label: str) -> list[str]:
    """The cells after `label` on its line."""
    match = re.search(rf"^\s*{re.escape(label)}\s+(.+)$", text, flags=re.MULTILINE)
    assert match, label
    return match.group(1).split()


def test_arm_d_s_summary_counts_what_the_region_reads_answered(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    """The demo's normal reads list no finding and answer every question absent."""
    setup.main(setup.args(setup.tmp / "out", "--arms", "D"))

    text = capsys.readouterr().out
    assert (
        "region reads, studies of 2, per concept present / indeterminate / absent / none: "
        "what the replies said | what the evidence kept"
    ) in text
    assert _row(text, "CARDIOMEGALY") == ["0", "0", "2", "0", "|", "0", "0", "2", "0"]
    # never asked as a question, so never answered or kept
    assert _row(text, "LUNG_OPACITY") == ["0", "0", "0", "2", "|", "0", "0", "0", "2"]
    assert (
        "zooms: present_definite 0, present_probable 0, indeterminate 0, absent 0, unparsed 0"
        in text
    )


def test_several_template_sets_run_on_the_same_images_and_models(setup: Setup) -> None:
    out = setup.tmp / "out"

    assert setup.main(setup.args(out, "--template-sets", "V0,V1")) == 0

    (v0,) = _runs(out, "D-V0")
    (v1,) = _runs(out, "D-V1")
    assert len(_runs(out, "D")) == 2 and len(_runs(out, "A")) == 1  # arm A once
    assert setup.built == 1  # the models are loaded once
    runs = [load_run(v0), load_run(v1)]
    assert [r.manifest.config["templates"]["id"] for r in runs] == [
        "templates-v0.1",
        "templates-v0.1-region-v1",
    ]
    assert [r.manifest.config["template_set_name"] for r in runs] == ["V0", "V1"]
    assert {s.study_hash for s in runs[0].studies} == {s.study_hash for s in runs[1].studies}
    assert setup.given["templates"].id == "templates-v0.1"  # the first set builds the backends


def test_each_set_is_summarised_and_the_sets_are_compared(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.main(setup.args(setup.tmp / "out", "--template-sets", "V0,V2", "--arms", "D"))

    text = capsys.readouterr().out
    assert "arm D (seed graph), template set V0 (templates-v0.1): studies 2" in text
    assert "arm D (seed graph), template set V2 (templates-v0.1-region-v2): studies 2" in text
    comparison = text[text.index("template sets compared") :]
    assert _row(comparison, "set") == ["V0", "said", "V0", "kept", "V2", "said", "V2", "kept"]
    assert _row(comparison, "CARDIOMEGALY") == ["0/0/2"] * 4
    assert _row(comparison, "zooms") == ["0/0/0/0/0", "-", "0/0/0/0/0", "-"]
    calls = _row(comparison, "calls per study")
    assert calls[0] == calls[2] and calls[1] == calls[3] == "-"
    assert "PLACEHOLDER" not in text


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--template-sets", "V0,V10"], "V10"),
        (["--template-sets", ""], "template-sets"),
        (["--template-sets", "V1", "--templates", "x.yaml"], "not both"),
    ],
)
def test_an_unknown_set_or_both_options_are_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str], extra: list[str], message: str
) -> None:
    out = setup.tmp / "out"

    assert setup.main(setup.args(out, *extra)) == 2
    assert message in capsys.readouterr().err
    assert setup.built == 0 and not out.exists()


# ---------------------------------------------------------------------------
# the VLM per run (decision 0020 amendment 2026-11-20)
# ---------------------------------------------------------------------------

MEDGEMMA = {
    "family": "medgemma",
    "model_id": "google/medgemma-4b-it",
    "revision": "e" * 40,
    "dtype": "float32",
    "device": "auto",
}


def _vlm_file(setup: Setup, data: Any, name: str = "vlm.yaml") -> Path:
    path = setup.tmp / name
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_a_vlm_file_replaces_only_the_configuration_s_vlm(setup: Setup) -> None:
    from chestxpg.models import BackendsConfig, ModelFamily

    vlm = _vlm_file(setup, {"vlm": MEDGEMMA})

    assert setup.main(setup.args(setup.tmp / "out", "--vlm", str(vlm))) == 0

    given, configured = setup.given["config"], BackendsConfig.from_file(setup.config)
    assert given.vlm.family is ModelFamily.MEDGEMMA
    assert (given.vlm.model_id, given.vlm.dtype) == ("google/medgemma-4b-it", "float32")
    assert given.roles == configured.roles and given.classifier == configured.classifier
    assert given.text_models == configured.text_models


def test_the_template_sets_run_with_the_vlm_a_file_chooses(setup: Setup) -> None:
    out = setup.tmp / "out"
    vlm = _vlm_file(setup, {"vlm": MEDGEMMA})

    assert setup.main(setup.args(out, "--vlm", str(vlm), "--template-sets", "V3,V4")) == 0

    assert setup.built == 1  # one model for both sets
    assert setup.given["config"].vlm.model_id == "google/medgemma-4b-it"
    assert [p.name.split("-")[2] for p in _runs(out, "D")] == ["V3", "V4"]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"vlm": MEDGEMMA, "roles": {"verifier": "vlm"}}, "--vlm"),
        ([MEDGEMMA], "--vlm"),
        ({"vlm": {**MEDGEMMA, "family": "causal-lm"}}, "not a vision model"),
        ({"vlm": {**MEDGEMMA, "revision": "main"}}, "revision"),
    ],
)
def test_a_vlm_file_that_is_not_one_vision_model_is_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str], data: Any, message: str
) -> None:
    out = setup.tmp / "out"
    vlm = _vlm_file(setup, data)

    assert setup.main(setup.args(out, "--vlm", str(vlm))) == 2
    assert message in capsys.readouterr().err
    assert setup.built == 0 and not out.exists()


def test_a_vlm_file_that_cannot_be_read_is_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    out = setup.tmp / "out"

    assert setup.main(setup.args(out, "--vlm", str(setup.tmp / "missing.yaml"))) == 2
    assert "--vlm" in capsys.readouterr().err
    assert setup.built == 0


# -- --quality-flags (decisions 0010 and 0020, 2026-11-20 amendments) -----------------------

# every quality field fine, yet every region flagged with a reason: what MedGemma-4B answered on
# NIH images
REGIONS = list(VOCAB.region_ids())
FLAGGED = {
    "projection": "PA",
    "rotation": "none",
    "inspiration": "adequate",
    "penetration": "adequate",
    "affected_regions": [{"region": r, "reason": "cut_off"} for r in REGIONS],
}


def _negatives(run_dir: Path) -> list[int]:
    """Per study, the negative sentences of its report."""
    return [
        sum(s.kind.value == "negative" for s in study.final_state.report.sentences)
        for study in load_run(run_dir).studies
        if study.final_state.report
    ]


def _not_applied(run_dir: Path) -> list[list[str]]:
    """Per study, the details of its `quality_flag_not_applied` records."""
    return [
        [f.detail for f in study.final_state.failures if f.code.value == "quality_flag_not_applied"]
        for study in load_run(run_dir).studies
    ]


def test_by_default_the_quality_flags_are_logged_but_not_applied(setup: Setup) -> None:
    setup.quality = FLAGGED
    out = setup.tmp / "out"

    assert setup.main(setup.args(out, "--arms", "D")) == 0

    (run_dir,) = _runs(out, "D")
    run = load_run(run_dir)
    assert run.manifest.config["quality_flags"] == "advisory"
    assert [s.final_state.quality.flags for s in run.studies] == [[], []]
    assert {s.final_state.quality.projection for s in run.studies} == {"PA"}  # fields kept
    assert _not_applied(run_dir) == [[f"{r}: cut_off" for r in REGIONS]] * 2
    assert all(n > 0 for n in _negatives(run_dir))  # nothing stops the normal reads' negatives
    quality_calls = [c for c in run.calls if c.node_id == "quality_check"]
    assert all(c.parsed_output == FLAGGED for c in quality_calls)  # logged as given


def test_hedge_applies_the_flags_as_the_spec_has_them(setup: Setup) -> None:
    setup.quality = FLAGGED
    out = setup.tmp / "out"

    assert setup.main(setup.args(out, "--arms", "D", "--quality-flags", "hedge")) == 0

    (run_dir,) = _runs(out, "D")
    run = load_run(run_dir)
    assert run.manifest.config["quality_flags"] == "hedge"
    assert [s.final_state.quality.flags for s in run.studies] == [REGIONS] * 2
    assert _not_applied(run_dir) == [[], []]
    assert _negatives(run_dir) == [0, 0]  # no negative where a region is flagged


@pytest.mark.parametrize("mode", ["advisory", "hedge"])
def test_the_summary_names_the_mode(
    setup: Setup, capsys: pytest.CaptureFixture[str], mode: str
) -> None:
    setup.main(setup.args(setup.tmp / "out", "--quality-flags", mode))

    assert f"quality flags: {mode}" in capsys.readouterr().out


def test_every_template_set_runs_with_the_mode(setup: Setup) -> None:
    setup.quality = FLAGGED
    out = setup.tmp / "out"

    assert setup.main(setup.args(out, "--template-sets", "V0,V3", "--quality-flags", "hedge")) == 0

    runs = _runs(out, "D")
    assert len(runs) == 2
    for run_dir in runs:
        run = load_run(run_dir)
        assert run.manifest.config["quality_flags"] == "hedge"
        assert {tuple(s.final_state.quality.flags) for s in run.studies} == {tuple(REGIONS)}


@pytest.mark.parametrize("extra", [["--quality-flags", "ignore"], ["--ignore-quality-flags"]])
def test_an_unknown_mode_or_the_old_option_is_refused(setup: Setup, extra: list[str]) -> None:
    with pytest.raises(SystemExit):
        setup.main(setup.args(setup.tmp / "out", *extra))
    assert setup.built == 0
