"""scripts/run_test.py (decision 0025): one arm on TEST, once, only with a signed
pre-registration, a clean commit, the frozen graph and templates and the frozen computing setup;
an interrupted run resumes without repeating a completed study.

Synthetic data only: the M0 fixture, made-up image bytes and key, scripted backends."""

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.arms import load_agent_run, load_single_pass_run
from chestxpg.data.references import read_manifest
from chestxpg.enums import Split
from chestxpg.tracing import load_run
from tests.conftest import REPO_ROOT
from tests.fakes.smoke import ScriptedSmokeBackends
from tests.integration.test_run_pilot import KEY, VOCAB, Data

pytestmark = pytest.mark.integrity

COMMIT = "abc1234"
SIGNED = """# Pre-registration

**Signatures** (both required)

| Researcher | Signature | Date |
|---|---|---|
| First | F. Researcher | 2026-12-01 |
| Second | S. Researcher | 2026-12-02 |

## 1. Scope
"""


def _script() -> Any:
    spec = importlib.util.spec_from_file_location("run_test", REPO_ROOT / "scripts" / "run_test.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _setup(**changes: Any) -> dict[str, Any]:
    fake = ScriptedSmokeBackends(VOCAB).manifest_config()
    real = yaml.safe_load((REPO_ROOT / "config" / "test_setup.yaml").read_text(encoding="utf-8"))
    return {
        "models": fake["models"],
        "quality_flags": "advisory",
        "other_placeholders": real["other_placeholders"],
    } | changes


class Runner:
    def __init__(self, data: Data, tmp: Path) -> None:
        self.data = data
        self.setup = tmp / "test_setup.yaml"
        self.setup.write_text(yaml.safe_dump(_setup()), encoding="utf-8")
        self.text = SIGNED
        self.version = "0123abc"
        self.rows = read_manifest(data.manifests / "manifest_test.csv")

    def main(self, *extra: str, arm: str = "D") -> int:
        script = _script()
        script.PILOT.BACKEND_FACTORY = self.data.factory
        script.PILOT.CLOCK = self.data.clock
        script.TEST_SETUP = self.setup
        script.PREREGISTRATION_AT = lambda commit: self.text
        script.CODE_VERSION = lambda: self.version
        args = [
            "--manifest-dir", str(self.data.manifests), "--jpg-dir", str(self.data.jpg),
            "--config", str(self.data.config), "--out", str(self.data.out),
            "--arm", arm, "--preregistration", COMMIT, *extra,
        ]  # fmt: skip
        code: int = script.main(args)
        return code


@pytest.fixture
def test(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Runner:
    monkeypatch.setenv("CHESTXPG_HASH_KEY", KEY)
    for variable in ("CHESTXPG_MANIFEST_DIR", "CHESTXPG_JPG_DIR"):
        monkeypatch.delenv(variable, raising=False)
    return Runner(Data(tmp_path), tmp_path)


def test_arm_d_runs_every_test_study_in_order(test: Runner) -> None:
    assert test.main() == 0
    (run_dir,) = test.data.runs("test-D-")
    run = load_run(run_dir)
    assert run.manifest.split is Split.TEST
    assert [s.study_hash for s in run.studies] == [r.study_hash for r in test.rows]
    assert run.manifest.config["preregistration"] == COMMIT
    assert run.manifest.config["continues"] is None
    assert run.manifest.config["max_calls"] == 29
    assert run.manifest.config["quality_flags"] == "advisory"
    assert run.manifest.code_version == "0123abc"


def test_arms_b_and_a_run(test: Runner) -> None:
    assert test.main(arm="B") == 0
    assert test.main(arm="A") == 0
    (b_dir,) = test.data.runs("test-B-")
    (a_dir,) = test.data.runs("test-A-")
    assert len(load_agent_run(b_dir).studies) == len(test.rows)
    assert load_agent_run(b_dir).manifest.config["max_calls"] == 11
    assert len(load_single_pass_run(a_dir).studies) == len(test.rows)


def test_an_arm_runs_once(test: Runner, capsys: pytest.CaptureFixture[str]) -> None:
    assert test.main() == 0
    assert test.main() == 2
    assert "runs once per arm" in capsys.readouterr().err
    assert len(test.data.runs("test-D-")) == 1


def test_an_interrupted_run_resumes_without_repeating_a_study(test: Runner) -> None:
    assert test.main() == 0
    (first,) = test.data.runs("test-D-")
    studies = first / "studies.jsonl"
    lines = studies.read_text(encoding="utf-8").splitlines()
    assert len(lines) >= 2
    # the crash: the second record half written
    studies.write_text(lines[0] + "\n" + lines[1][: len(lines[1]) // 2], encoding="utf-8")

    assert test.main("--resume", str(first)) == 0
    continued = first.parent / f"{first.name}-cont1"
    run = load_run(continued)
    assert run.manifest.config["continues"] == first.name
    done = load_run(continued).studies
    assert [s.study_hash for s in done] == [r.study_hash for r in test.rows[1:]]


def test_resume_of_a_complete_run_is_refused(
    test: Runner, capsys: pytest.CaptureFixture[str]
) -> None:
    assert test.main() == 0
    (first,) = test.data.runs("test-D-")
    assert test.main("--resume", str(first)) == 2
    assert "already complete" in capsys.readouterr().err


def test_resume_needs_a_run_of_the_same_arm(test: Runner) -> None:
    assert test.main(arm="A") == 0
    (a_run,) = test.data.runs("test-A-")
    assert test.main("--resume", str(a_run)) == 2


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (SIGNED.replace("F. Researcher", ""), "not signed and dated by: First"),
        (SIGNED.replace("2026-12-02", ""), "not signed and dated by: Second"),
        ("# no table\n", "no signature table"),
    ],
)
def test_an_unsigned_preregistration_is_refused(
    test: Runner, text: str, message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    test.text = text
    assert test.main() == 2
    assert message in capsys.readouterr().err
    assert not test.data.out.exists() or not test.data.runs("test-")


@pytest.mark.parametrize("version", ["0123abc-dirty", "unknown"])
def test_a_dirty_tree_is_refused(test: Runner, version: str) -> None:
    test.version = version
    assert test.main() == 2


def test_a_different_setup_is_refused(test: Runner, capsys: pytest.CaptureFixture[str]) -> None:
    changed = _setup()
    changed["models"]["vlm"]["model_id"] = "another-model"
    test.setup.write_text(yaml.safe_dump(changed | {"quality_flags": "hedge"}), encoding="utf-8")
    assert test.main() == 2
    err = capsys.readouterr().err
    assert "models.vlm.model_id" in err and "quality_flags" in err


def test_setup_differences() -> None:
    script = _script()
    want = {"models": {"vlm": {"revision": "r", "image_processor": {"a": 1}}}, "x": [1]}
    same = {"models": {"vlm": {"revision": "r", "image_processor": {"a": 1}, "more": 2}}, "x": [1]}
    assert script.setup_differences(same, want) == []
    other = {"models": {"vlm": {"revision": "s", "image_processor": {"a": 2}}, "refiner": {}}}
    assert script.setup_differences(other, want) == [
        "models.refiner", "models.vlm.image_processor", "models.vlm.revision", "x",
    ]  # fmt: skip


def test_output_inside_the_repository_is_refused(test: Runner) -> None:
    test.data.out = REPO_ROOT / "runs-not-allowed"
    assert test.main() == 2
    assert not test.data.out.exists()


def test_the_frozen_setup_file_pins_the_preregistered_model() -> None:
    setup = yaml.safe_load((REPO_ROOT / "config" / "test_setup.yaml").read_text(encoding="utf-8"))
    vlm = setup["models"]["vlm"]
    assert (vlm["model_id"], vlm["revision"], vlm["dtype"]) == (
        "google/medgemma-4b-it", "290cda5eeccbee130f987c4ad74a59ae6f196408", "bfloat16",
    )  # fmt: skip
    assert set(setup["models"]) == {"vlm", "guidance", "controller", "verifier"}
    assert setup["quality_flags"] == "advisory"
    assert KEY  # the fixture's made-up key is in use, never a real one
