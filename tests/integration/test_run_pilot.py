"""scripts/run_pilot.py (decision 0018): arm A and the seed graph (arm D) on the first N
studies of a split manifest, with the draft template set, the keyed study hashes and an integer
call cap; run logs outside the repository; counts only on screen. Its --determinism mode reruns
studies of an earlier arm-D run and prints only the share whose report, evidence and calls are
identical (spec v0.7 §6 step 3).

Synthetic data only: the M0 pipeline's synthetic MIMIC-CXR fixture, with made-up bytes for the
images, a made-up key and scripted backends. No real data and no model."""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.arms import load_single_pass_run
from chestxpg.data import pipeline
from chestxpg.data.hashing import file_sha256
from chestxpg.data.references import read_manifest
from chestxpg.enums import Arm, Split
from chestxpg.graph.io import graph_sha256
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.models import TextRole
from chestxpg.tracing import load_run
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.mimic import install_fixture
from tests.fakes.smoke import ScriptedSmokeBackends
from tests.unit.tracing.conftest import counting_clock

pytestmark = pytest.mark.integrity

VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
KEY = "synthetic-runner-key-not-a-real-one"
SEED = GraphRegistry(REPO_ROOT / DEFAULT_REGISTRY_DIR).get("seed-v1")
CARDIOMEGALY = {
    "findings": [
        {
            "region": "heart",
            "concept": "CARDIOMEGALY",
            "assertion": "present_definite",
            "side": "n/a",
            "zone": "n/a",
            "severity": "n/a",
        }
    ],
    "yes_no": [{"region": "heart", "concept": "CARDIOMEGALY", "answer": "present_definite"}],
}


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "run_pilot", REPO_ROOT / "scripts" / "run_pilot.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class OneImageDiffers(ScriptedSmokeBackends):
    """The scripted backends, except that one image's heart read finds cardiomegaly."""

    def __init__(self, image_ref: str) -> None:
        super().__init__(VOCAB)
        (normal,) = self.vlm.scripts["assess_region:heart"]
        self.vlm.scripts["assess_region:heart"] = [
            lambda request: CARDIOMEGALY if request.image_ref == image_ref else normal
        ]


class Data:
    """A synthetic MIMIC-CXR layout with its manifests, image files and a model config."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        dirs = install_fixture(tmp / "data")
        self.jpg = dirs.jpg
        self.manifests = tmp / "manifests"
        pipeline.prepare(
            dirs.jpg,
            dirs.reports,
            self.manifests,
            VOCAB,
            seed=7,
            hash_key=KEY.encode(),
            pilot_size=2,
            confirm_size=2,
        )
        for manifest in self.manifests.glob("manifest_*.csv"):
            for row in read_manifest(manifest):
                image = self.jpg / row.image_path
                image.parent.mkdir(parents=True, exist_ok=True)
                image.write_bytes(f"synthetic image of {row.study_hash}".encode())
        self.pilot = read_manifest(self.manifests / "manifest_pilot.csv")
        self.config = tmp / "models.yaml"
        vlm = {"family": "qwen2.5-vl", "model_id": "Qwen/Qwen2.5-VL-7B-Instruct"}
        roles = {role.value: "vlm" for role in TextRole}
        self.config.write_text(
            yaml.safe_dump({"vlm": {**vlm, "revision": "f" * 40}, "roles": roles}),
            encoding="utf-8",
        )
        self.out = tmp / "runs"
        self.factory: Any = lambda *_: ScriptedSmokeBackends(VOCAB)
        self.clock = counting_clock()  # distinct run-directory stamps

    def image_ref(self, n: int) -> str:
        return file_sha256(self.jpg / self.pilot[n].image_path)

    def args(self, *extra: str, cap: str = "29", data: bool = True) -> list[str]:
        paths = ["--manifest-dir", str(self.manifests), "--jpg-dir", str(self.jpg)] if data else []
        return [
            *paths,
            "--config",
            str(self.config),
            "--out",
            str(self.out),
            "--max-calls",
            cap,
            *extra,
        ]

    def main(self, args: list[str], *, pin: Path | None = None) -> int:
        script = _script()
        script.REPO_ROOT = self.tmp / "repo"
        script.BACKEND_FACTORY = self.factory
        script.CLOCK = self.clock
        if pin is not None:
            script.FROZEN_PIN = pin
        code: int = script.main(args)
        return code

    def runs(self, prefix: str) -> list[Path]:
        return sorted(p for p in self.out.iterdir() if p.name.startswith(prefix))


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Data:
    monkeypatch.setenv("CHESTXPG_HASH_KEY", KEY)
    for variable in ("CHESTXPG_MANIFEST_DIR", "CHESTXPG_JPG_DIR"):
        monkeypatch.delenv(variable, raising=False)
    return Data(tmp_path)


# ---------------------------------------------------------------------------
# a run
# ---------------------------------------------------------------------------


def test_both_arms_run_on_the_first_n_pilot_studies(data: Data) -> None:
    assert data.main(data.args("--limit", "1")) == 0

    (graph_dir,) = data.runs("pilot-D-")
    (single_dir,) = data.runs("pilot-A-")
    graph, single = load_run(graph_dir), load_single_pass_run(single_dir)
    first = data.pilot[0].study_hash
    assert [s.study_hash for s in graph.studies] == [first]
    assert [s.study_hash for s in single.studies] == [first]
    assert graph.studies[0].final_state.image_ref == data.image_ref(0)
    assert graph.manifest.split is single.manifest.split is Split.PILOT
    assert (graph.manifest.arm, single.manifest.arm) == (Arm.D, Arm.A)


def test_the_manifest_records_the_cap_the_data_and_the_code(data: Data) -> None:
    data.main(data.args("--arms", "D"))

    (graph_dir,) = data.runs("pilot-D-")
    manifest = load_run(graph_dir).manifest
    assert manifest.graph_id == "seed-v1"
    assert manifest.graph_sha256 == graph_sha256(SEED)
    assert manifest.config["max_calls"] == SEED.budget.max_calls == 29
    assert manifest.config["data"] == {
        "manifest": "manifest_pilot.csv",
        "manifest_sha256": file_sha256(data.manifests / "manifest_pilot.csv"),
        "studies": 2,
        "study_hash": "hmac-sha256",
    }
    assert manifest.config["models"] == ScriptedSmokeBackends(VOCAB).manifest_config()["models"]
    assert manifest.code_version


# every region flagged with a reason (decision 0010 amendment 2026-11-20)
FLAGGED = {
    "projection": "PA",
    "rotation": "none",
    "inspiration": "adequate",
    "penetration": "adequate",
    "affected_regions": [{"region": r, "reason": "cut_off"} for r in VOCAB.region_ids()],
}


def _flagged(data: Data) -> None:
    data.factory = lambda *_: ScriptedSmokeBackends(VOCAB, quality=FLAGGED)


def test_the_quality_flags_are_advisory_by_default_and_recorded(data: Data) -> None:
    _flagged(data)
    data.main(data.args("--arms", "D"))

    (graph_dir,) = data.runs("pilot-D-")
    run = load_run(graph_dir)
    assert run.manifest.config["quality_flags"] == "advisory"
    assert [s.final_state.quality.flags for s in run.studies] == [[], []]
    codes = {f.code.value for s in run.studies for f in s.final_state.failures}
    assert "quality_flag_not_applied" in codes


def test_hedge_applies_the_quality_flags(data: Data) -> None:
    _flagged(data)
    data.main(data.args("--arms", "D", "--quality-flags", "hedge"))

    (graph_dir,) = data.runs("pilot-D-")
    run = load_run(graph_dir)
    assert run.manifest.config["quality_flags"] == "hedge"
    assert {tuple(s.final_state.quality.flags) for s in run.studies} == {tuple(VOCAB.region_ids())}


def test_an_unknown_quality_flags_mode_is_refused(data: Data) -> None:
    with pytest.raises(SystemExit):
        data.main(data.args("--quality-flags", "ignore"))
    assert not data.out.exists()  # refused before anything ran


def test_the_script_prints_counts_only(data: Data, capsys: pytest.CaptureFixture[str]) -> None:
    data.main(data.args())

    out = capsys.readouterr().out
    assert "arm D (seed graph): studies 2" in out
    assert "arm A (single pass): studies 2" in out
    for row in data.pilot:
        for value in (row.study_hash, row.subject_id, row.study_id, row.dicom_id):
            assert value not in out
    assert str(data.tmp) not in out
    assert "No cardiomegaly" not in out  # no report sentence


def test_pool_studies_may_be_run(data: Data) -> None:
    assert data.main(data.args("--split", "POOL", "--limit", "1", "--arms", "D")) == 0
    (graph_dir,) = data.runs("pool-D-")
    assert load_run(graph_dir).manifest.split is Split.POOL


def test_the_data_paths_may_come_from_the_environment(
    data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHESTXPG_MANIFEST_DIR", str(data.manifests))
    monkeypatch.setenv("CHESTXPG_JPG_DIR", str(data.jpg))

    assert data.main(data.args("--limit", "1", "--arms", "A", data=False)) == 0


# ---------------------------------------------------------------------------
# refusals
# ---------------------------------------------------------------------------


def _refused(data: Data, capsys: pytest.CaptureFixture[str], args: list[str]) -> str:
    assert data.main(args) == 2
    assert not data.out.exists() or not any(data.out.iterdir())
    err = capsys.readouterr().err
    assert str(data.tmp) not in err
    return err


def test_without_max_calls_the_frozen_seed_s_cap_is_used(data: Data) -> None:
    args = data.args("--arms", "D")
    del args[args.index("--max-calls") : args.index("--max-calls") + 2]

    assert data.main(args) == 0
    (graph_dir,) = data.runs("pilot-D-")
    assert load_run(graph_dir).manifest.config["max_calls"] == 29


def test_a_log_directory_inside_the_repository_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    args = data.args()
    args[args.index("--out") + 1] = str(data.tmp / "repo" / "runs" / "p0")

    assert "outside" in _refused(data, capsys, args)


@pytest.mark.parametrize("split", ["CONFIRM", "TEST"])
def test_confirm_and_test_are_refused(
    data: Data, capsys: pytest.CaptureFixture[str], split: str
) -> None:
    """Spec v0.7 §6 step 1: never a non-frozen graph on CONFIRM or TEST; the seed and the
    template set are drafts."""
    assert "pre-registration" in _refused(data, capsys, data.args("--split", split))


def test_without_data_paths_it_names_the_variables(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    err = _refused(data, capsys, data.args(data=False))

    assert "CHESTXPG_MANIFEST_DIR" in err


@pytest.mark.parametrize("key", [None, "chestxpg-test-key-not-secret"])
def test_without_a_real_key_it_stops(
    data: Data, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    if key is None:
        monkeypatch.delenv("CHESTXPG_HASH_KEY")
    else:
        monkeypatch.setenv("CHESTXPG_HASH_KEY", key)

    _refused(data, capsys, data.args())


def test_a_hash_the_key_does_not_give_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHESTXPG_HASH_KEY", "another-synthetic-key")

    assert "key" in _refused(data, capsys, data.args())


def test_a_missing_image_is_refused_without_its_path(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    (data.jpg / data.pilot[1].image_path).unlink()

    err = _refused(data, capsys, data.args())
    assert "image" in err and data.pilot[1].dicom_id not in err


def test_the_placeholder_template_set_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    placeholder = REPO_ROOT / "config" / "templates" / "smoke_placeholder.yaml"

    assert "placeholder" in _refused(data, capsys, data.args("--templates", str(placeholder)))


# ---------------------------------------------------------------------------
# --determinism (spec v0.7 §6 step 3)
# ---------------------------------------------------------------------------


def _earlier(data: Data, *extra: str) -> Path:
    assert data.main(data.args("--arms", "D", *extra)) == 0
    (graph_dir,) = data.runs("pilot-D-")
    return graph_dir


def test_a_rerun_of_the_same_studies_prints_only_the_identical_share(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    earlier = _earlier(data)
    capsys.readouterr()

    assert data.main(data.args("--determinism", str(earlier))) == 0

    assert capsys.readouterr().out.splitlines() == ["determinism: 2 of 2 studies identical (1.000)"]
    (rerun,) = data.runs("pilot-D-determinism-")
    assert [s.study_hash for s in load_run(rerun).studies] == [r.study_hash for r in data.pilot]


def test_a_study_whose_outputs_differ_is_not_counted(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    earlier = _earlier(data)
    capsys.readouterr()
    second = data.image_ref(1)
    data.factory = lambda *_: OneImageDiffers(second)

    assert data.main(data.args("--determinism", str(earlier))) == 0

    assert capsys.readouterr().out.splitlines() == ["determinism: 1 of 2 studies identical (0.500)"]


def test_a_given_list_of_studies_is_rerun(data: Data, capsys: pytest.CaptureFixture[str]) -> None:
    earlier = _earlier(data)
    capsys.readouterr()
    studies = data.tmp / "studies.txt"
    studies.write_text(data.pilot[1].study_hash + "\n", encoding="utf-8")

    assert data.main(data.args("--determinism", str(earlier), "--studies", str(studies))) == 0

    assert capsys.readouterr().out.splitlines() == ["determinism: 1 of 1 studies identical (1.000)"]
    (rerun,) = data.runs("pilot-D-determinism-")
    assert [s.study_hash for s in load_run(rerun).studies] == [data.pilot[1].study_hash]


def test_a_study_not_in_the_earlier_run_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    earlier = _earlier(data, "--limit", "1")
    studies = data.tmp / "studies.txt"
    studies.write_text(data.pilot[1].study_hash + "\n", encoding="utf-8")
    capsys.readouterr()

    assert data.main(data.args("--determinism", str(earlier), "--studies", str(studies))) == 2
    assert "earlier run" in capsys.readouterr().err


def test_a_rerun_with_another_setup_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    earlier = _earlier(data)
    capsys.readouterr()

    # an earlier run that recorded another cap (seed-v1's is fixed, so it is edited in)
    manifest = earlier / "manifest.json"
    recorded = json.loads(manifest.read_text(encoding="utf-8"))
    recorded["config"]["max_calls"] = 31
    manifest.write_text(json.dumps(recorded), encoding="utf-8")
    assert data.main(data.args("--determinism", str(earlier))) == 2
    assert "setup" in capsys.readouterr().err
    assert data.runs("pilot-D-determinism-") == []


def test_a_rerun_with_another_quality_flags_mode_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    earlier = _earlier(data)
    capsys.readouterr()

    assert data.main(data.args("--determinism", str(earlier), "--quality-flags", "hedge")) == 2
    assert "quality_flags" in capsys.readouterr().err
    assert data.runs("pilot-D-determinism-") == []


def test_an_earlier_run_that_recorded_no_mode_hedged(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    """Runs before the mode was recorded applied the flags: only a hedge rerun matches them."""
    earlier = _earlier(data)
    path = earlier / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    del manifest["config"]["quality_flags"]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    capsys.readouterr()

    assert data.main(data.args("--determinism", str(earlier))) == 2
    assert "quality_flags" in capsys.readouterr().err
    assert data.main(data.args("--determinism", str(earlier), "--quality-flags", "hedge")) == 0


def test_the_determinism_check_runs_arm_d_only(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    earlier = _earlier(data)
    capsys.readouterr()

    assert data.main(data.args("--determinism", str(earlier), "--arms", "A")) == 2
    assert "arm D" in capsys.readouterr().err


def test_the_image_refs_are_the_files_hashes(data: Data) -> None:
    assert (
        data.image_ref(0)
        == hashlib.sha256((data.jpg / data.pilot[0].image_path).read_bytes()).hexdigest()
    )


@pytest.mark.parametrize("cap", ["27", "31"])
def test_a_cap_other_than_the_frozen_seed_s_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str], cap: str
) -> None:
    """seed-v1 is frozen with the cap 29 (spec §20 #42; decision 0012 amendment 2026-11-24)."""
    assert "the cap 29" in _refused(data, capsys, data.args(cap=cap))


# ---------------------------------------------------------------------------
# --offset (task 3d C2): studies N+1 ... N+limit, for the check run on PILOT 51-100
# ---------------------------------------------------------------------------


def test_offset_skips_the_first_studies_in_both_arms(data: Data) -> None:
    assert data.main(data.args("--offset", "1", "--limit", "1")) == 0

    (graph_dir,) = data.runs("pilot-D-")
    (single_dir,) = data.runs("pilot-A-")
    second = data.pilot[1].study_hash
    assert [s.study_hash for s in load_run(graph_dir).studies] == [second]
    assert [s.study_hash for s in load_single_pass_run(single_dir).studies] == [second]
    assert load_run(graph_dir).manifest.config["data"]["offset"] == 1


def test_without_offset_the_manifest_records_none(data: Data) -> None:
    assert data.main(data.args("--limit", "1", "--arms", "D")) == 0

    (graph_dir,) = data.runs("pilot-D-")
    assert "offset" not in load_run(graph_dir).manifest.config["data"]


def test_an_offset_past_the_manifest_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "--offset" in _refused(data, capsys, data.args("--offset", str(len(data.pilot))))


def test_offset_with_determinism_is_refused(data: Data, capsys: pytest.CaptureFixture[str]) -> None:
    """A determinism rerun takes the earlier run's studies; an offset would be ignored."""
    earlier = _earlier(data, "--limit", "1")
    capsys.readouterr()

    assert data.main(data.args("--determinism", str(earlier), "--offset", "1")) == 2
    assert "--offset" in capsys.readouterr().err
    assert data.runs("pilot-D-determinism-") == []


def test_a_negative_offset_is_refused(data: Data) -> None:
    with pytest.raises(SystemExit) as caught:
        data.main(data.args("--offset", "-1"))
    assert caught.value.code == 2


def test_the_manifest_records_the_other_placeholder_words(data: Data) -> None:
    from chestxpg.executor.runners import DEFAULT_OTHER_TEXT, load_other_placeholders

    data.main(data.args("--arms", "D"))

    (graph_dir,) = data.runs("pilot-D-")
    recorded = load_run(graph_dir).manifest.config["other_placeholders"]
    assert recorded == sorted(load_other_placeholders(REPO_ROOT / DEFAULT_OTHER_TEXT))


def test_a_rerun_of_a_run_that_recorded_no_placeholder_words_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    """Runs before the list was recorded kept placeholder OTHER texts: a rerun now would not."""
    earlier = _earlier(data)
    path = earlier / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    del manifest["config"]["other_placeholders"]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    capsys.readouterr()

    assert data.main(data.args("--determinism", str(earlier))) == 2
    assert "other_placeholders" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# the template set frozen at M3 (decision 0020 amendment 2026-11-25)
# ---------------------------------------------------------------------------

FROZEN_PIN = REPO_ROOT / "config" / "templates" / "frozen.yaml"


def test_the_frozen_set_is_the_default_and_recorded(data: Data) -> None:
    assert data.main(data.args("--arms", "D")) == 0
    (graph_dir,) = data.runs("pilot-D-")
    config = load_run(graph_dir).manifest.config
    assert config["templates_frozen"] is True


def test_another_set_runs_but_is_recorded_as_not_frozen(data: Data) -> None:
    other = REPO_ROOT / "config" / "templates" / "region_v7.yaml"
    assert data.main(data.args("--arms", "D", "--templates", str(other))) == 0
    (graph_dir,) = data.runs("pilot-D-")
    assert load_run(graph_dir).manifest.config["templates_frozen"] is False


def test_a_changed_frozen_set_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    pin = yaml.safe_load(FROZEN_PIN.read_text(encoding="utf-8"))
    templates = tmp_path / "templates"
    templates.mkdir()
    source = FROZEN_PIN.parent
    for name in (pin["set"], "templates_v0.1.yaml"):
        (templates / name).write_bytes((source / name).read_bytes())
    with (templates / pin["set"]).open("a", encoding="utf-8") as handle:
        handle.write("\n# edited after the freeze\n")
    moved = templates / "frozen.yaml"
    moved.write_text(yaml.safe_dump(pin), encoding="utf-8")
    assert data.main(data.args("--arms", "D"), pin=moved) == 2
    assert "hash is not the pin" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# arm B, the no-graph agent (decision 0021)
# ---------------------------------------------------------------------------


def test_arm_b_runs_when_named_with_its_cap_and_logs(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    from chestxpg.arms import load_agent_run
    from chestxpg.enums import FailureCode

    assert data.main(data.args("--arms", "B")) == 0
    assert data.runs("pilot-D-") == [] and data.runs("pilot-A-") == []
    (agent_dir,) = data.runs("pilot-B-")
    run = load_agent_run(agent_dir)
    assert run.manifest.arm is Arm.B
    assert run.manifest.config["max_calls"] == 11
    assert run.manifest.config["templates_frozen"] is True
    assert [s.study_hash for s in run.studies] == [row.study_hash for row in data.pilot]
    # the scripted controller answers "proceed", not an arm-B action: the loop ends at once
    for study in run.studies:
        assert study.totals.calls == 3 and study.tools == [] and not study.revised
        assert FailureCode.INVALID_CHOICE in study.failures
    out = capsys.readouterr().out
    assert "arm B (no-graph agent): studies 2" in out
    for row in data.pilot:
        assert row.study_hash not in out


def test_the_default_arms_are_still_d_and_a(data: Data) -> None:
    assert data.main(data.args()) == 0
    assert data.runs("pilot-B-") == []
    assert len(data.runs("pilot-D-")) == len(data.runs("pilot-A-")) == 1


def test_a_changed_frozen_arm_b_set_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    pin_file = REPO_ROOT / "config" / "templates" / "frozen_arm_b.yaml"
    pin = yaml.safe_load(pin_file.read_text(encoding="utf-8"))
    templates = tmp_path / "templates"
    templates.mkdir()
    for name in (pin["set"], "templates_v0.1.yaml"):
        (templates / name).write_bytes((pin_file.parent / name).read_bytes())
    with (templates / pin["set"]).open("a", encoding="utf-8") as handle:
        handle.write("\n# edited after the freeze\n")
    moved = templates / "frozen_arm_b.yaml"
    moved.write_text(yaml.safe_dump(pin), encoding="utf-8")
    script = _script()
    script.REPO_ROOT = data.tmp / "repo"
    script.BACKEND_FACTORY = data.factory
    script.CLOCK = data.clock
    script.AGENT_PIN = moved
    assert script.main(data.args("--arms", "B")) == 2
    assert "arm B's frozen template set has changed" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# P2 options (researcher decision 2026-11-25, P2-design)
# ---------------------------------------------------------------------------


def _sample(data: Data, name: str = "p2") -> list[Any]:
    """A POOL draw in the manifest format: here simply a copy of the fixture's POOL manifest."""
    source = data.manifests / "manifest_pool.csv"
    (data.manifests / f"manifest_{name}.csv").write_bytes(source.read_bytes())
    return read_manifest(source)


def test_a_pool_sample_runs_its_own_manifest(data: Data) -> None:
    rows = _sample(data)
    assert data.main(data.args("--split", "POOL", "--sample", "p2", "--arms", "D")) == 0
    (run_dir,) = data.runs("pool-D-")
    run = load_run(run_dir)
    assert [s.study_hash for s in run.studies] == [r.study_hash for r in rows]
    assert run.manifest.config["sample"] == "p2"
    assert run.manifest.config["data"]["manifest"] == "manifest_p2.csv"


def test_a_sample_needs_the_pool_split(data: Data, capsys: pytest.CaptureFixture[str]) -> None:
    _sample(data)
    assert "give --split POOL" in _refused(data, capsys, data.args("--sample", "p2"))


def test_a_null_edit_runs_the_reworded_seed_as_its_own_graph(data: Data) -> None:
    import yaml

    assert data.main(data.args("--arms", "D", "--null-edit", "3")) == 0
    (run_dir,) = data.runs("pilot-D-")
    manifest = load_run(run_dir).manifest
    assert manifest.graph_id == "seed-v1-null3"
    assert manifest.graph_sha256 != graph_sha256(SEED)
    assert manifest.config["null_edit"]["number"] == 3
    edits = yaml.safe_load(
        (REPO_ROOT / "config" / "p2" / "null_edits.yaml").read_text(encoding="utf-8")
    )
    assert len(edits["edits"]) == 10


def test_a_null_edit_out_of_range_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "has 10 edits" in _refused(data, capsys, data.args("--arms", "D", "--null-edit", "11"))


def test_every_null_edit_passes_the_validator_and_changes_only_its_edge() -> None:
    script = _script()
    from chestxpg.vocab import load_vocabulary

    vocabulary = load_vocabulary(REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml")
    for number in range(1, 11):
        edited = script._null_edit(SEED, number, vocabulary)  # raises if a check fails
        changed = [
            (a.source, a.target) for a, b in zip(SEED.edges, edited.edges, strict=True) if a != b
        ]
        assert changed == [("decide_heart", "second_read_heart")]


def test_guided_of_runs_only_the_studies_that_called_guidance(data: Data) -> None:
    earlier = _earlier(data)
    decisions = earlier / "decisions.jsonl"
    lines = [json.loads(line) for line in decisions.read_text(encoding="utf-8").splitlines()]
    first = data.pilot[0].study_hash
    for line in lines:
        if line["study_hash"] == first:
            line["guidance_input_hash"] = "0" * 64
            break
    decisions.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")

    assert data.main(data.args("--arms", "D", "--null-edit", "1", "--guided-of", str(earlier))) == 0
    runs = sorted(data.runs("pilot-D-"))
    run = load_run(runs[-1])
    assert [s.study_hash for s in run.studies] == [first]
    assert run.manifest.config["guided_of"] == load_run(earlier).manifest.run_id


def test_guided_of_without_guidance_calls_is_refused(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    earlier = _earlier(data)
    capsys.readouterr()
    assert data.main(data.args("--arms", "D", "--guided-of", str(earlier))) == 2
    assert "no selected study made a guidance call" in capsys.readouterr().err
    assert data.runs("pilot-D-") == [earlier]


def _candidate(data: Data, **changes: Any) -> Path:
    """A dry-run candidate: seed-v1 with a new ID, parented on it; `changes` override graph
    fields."""
    graph = json.loads(SEED.model_dump_json(exclude_none=True))
    graph |= {"graph_id": "seed-v1-cand1", "parent_id": "seed-v1"} | changes
    path = data.tmp / "candidates" / "cand1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(graph), encoding="utf-8")
    return path


def test_a_candidate_graph_runs_on_pilot_as_its_own_graph(data: Data) -> None:
    path = _candidate(data)
    assert data.main(data.args("--arms", "D", "--candidate", str(path))) == 0
    (run_dir,) = data.runs("pilot-D-")
    manifest = load_run(run_dir).manifest
    assert manifest.graph_id == "seed-v1-cand1"
    assert manifest.config["candidate"] == {
        "graph_id": "seed-v1-cand1",
        "file_sha256": file_sha256(path),
    }


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"parent_id": "other"}, "not a child of seed-v1"),
        ({"budget": {"max_calls": 99, "reserved_for_guaranteed": 14}}, "fixed_field"),
        ({"coverage_list": ["heart"]}, "fixed_field"),
    ],
)
def test_a_candidate_must_be_a_guarded_child_of_the_seed(
    data: Data, capsys: pytest.CaptureFixture[str], changes: dict[str, Any], message: str
) -> None:
    path = _candidate(data, **changes)
    assert message in _refused(data, capsys, data.args("--arms", "D", "--candidate", str(path)))


def test_a_candidate_runs_on_pilot_only_and_arm_d_only(
    data: Data, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _candidate(data)
    assert "PILOT only" in _refused(
        data, capsys, data.args("--arms", "D", "--split", "POOL", "--candidate", str(path))
    )
    assert "give --arms D" in _refused(data, capsys, data.args("--candidate", str(path)))
    assert "not with --null-edit" in _refused(
        data, capsys, data.args("--arms", "D", "--null-edit", "1", "--candidate", str(path))
    )
