"""scripts/classifier_thresholds.py (spec v0.8 §20 #39; researcher decision 2026-11-24): the
second-read classifier's thresholds chosen on PILOT by the fixed rule, from the classifier's
probabilities and the CheXpert reference labels. Counts and fixed names only."""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.data import pipeline
from chestxpg.data.references import read_manifest
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.mimic import install_fixture

pytestmark = pytest.mark.integrity

KEY = "synthetic-threshold-key"
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "classifier_thresholds", REPO_ROOT / "scripts" / "classifier_thresholds.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


S = _script()


# ---- the rule ------------------------------------------------------------------------------


def test_candidates_are_the_multiples_of_the_step_inside_zero_and_one() -> None:
    values = S.candidates()
    assert values[0] == 0.05 and values[-1] == 0.95 and len(values) == 19
    assert 0.5 in values


def test_fewer_than_ten_reference_positives_takes_the_shared_threshold() -> None:
    choice = S.choose("Fracture", "FRACTURE", [0.9] * 40 + [0.1] * 10, reference=9, shared=0.75)
    assert choice.threshold == 0.75
    assert choice.flagged_at_placeholder == 40
    assert choice.flagged_at_threshold == 40
    assert choice.reason.startswith("shared: fewer than 10")


def test_the_shared_threshold_is_the_most_common_fitted_one() -> None:
    assert S.shared_threshold([0.75, 0.6, 0.75, 0.75, 0.75]) == 0.75
    assert S.shared_threshold([0.6, 0.75]) == 0.6  # a tie: the one nearer 0.5
    assert S.shared_threshold([]) == 0.5


def test_choose_all_gives_rare_labels_the_threshold_of_the_fitted_ones() -> None:
    over = [0.9] * 10 + [0.6] * 20 + [0.1] * 20  # 30 flagged at 0.5, 10 reference positives
    rare = [0.8] * 3 + [0.55] * 30 + [0.1] * 17
    choices = S.choose_all(
        [
            ("Atelectasis", "ATELECTASIS", over, 10),
            ("Lung Opacity", "LUNG_OPACITY", over, 10),
            ("Fracture", "FRACTURE", rare, 3),
        ]
    )
    assert [c.label for c in choices] == ["Atelectasis", "Lung Opacity", "Fracture"]
    assert choices[0].threshold == choices[1].threshold == 0.65
    assert choices[2].threshold == 0.65
    assert choices[2].flagged_at_threshold == 3


def test_flagging_within_half_and_twice_the_reference_keeps_the_placeholder() -> None:
    for flagged in (5, 10, 20):
        probabilities = [0.8] * flagged + [0.2] * (50 - flagged)
        choice = S.choose("Edema", "EDEMA", probabilities, reference=10)
        assert choice.threshold == 0.5, flagged
        assert choice.reason.startswith("kept: flags")


def test_over_calling_raises_the_threshold_to_match_the_reference_count() -> None:
    # 30 flagged at 0.5 against 10 reference positives: 10 are above 0.8
    probabilities = [0.9] * 10 + [0.6] * 20 + [0.1] * 20
    choice = S.choose("Lung Opacity", "LUNG_OPACITY", probabilities, reference=10)
    assert choice.flagged_at_placeholder == 30
    assert choice.flagged_at_threshold == 10
    assert 0.6 < choice.threshold <= 0.9
    assert choice.reason == "matched to the reference count"


def test_ties_take_the_threshold_nearest_the_placeholder() -> None:
    # every threshold in (0.6, 0.9] flags exactly the 10: the one nearest 0.5 is 0.65
    probabilities = [0.9] * 10 + [0.6] * 20 + [0.1] * 20
    choice = S.choose("Lung Opacity", "LUNG_OPACITY", probabilities, reference=10)
    assert choice.threshold == 0.65


def test_under_calling_lowers_the_threshold() -> None:
    probabilities = [0.9] * 2 + [0.3] * 10 + [0.01] * 38
    choice = S.choose("Effusion", "PLEURAL_EFFUSION", probabilities, reference=12)
    assert choice.flagged_at_placeholder == 2
    assert choice.threshold < 0.5
    assert choice.flagged_at_threshold == 12


# ---- the script on the synthetic MIMIC fixture ---------------------------------------------


class FakeModel:
    def __init__(self, labels: tuple[str, ...], value: float) -> None:
        self.labels = labels
        self.value = value
        self.images: list[Any] = []

    def predict(self, image: Any) -> dict[str, float]:
        self.images.append(image)
        return {label: self.value for label in self.labels}


class Setup:
    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        dirs = install_fixture(tmp / "data")
        self.jpg = dirs.jpg
        self.manifests = tmp / "manifests"
        pipeline.prepare(
            dirs.jpg,
            dirs.reports,
            self.manifests,
            VOCAB,
            seed=5,
            hash_key=KEY.encode(),
            pilot_size=2,
            confirm_size=2,
        )
        self.pilot = read_manifest(self.manifests / "manifest_pilot.csv")
        for row in self.pilot:
            image = self.jpg / row.image_path
            image.parent.mkdir(parents=True, exist_ok=True)
            image.write_bytes(b"synthetic image")
        self.config = tmp / "models.yaml"
        self.config.write_text(yaml.safe_dump(self._config(tmp)), encoding="utf-8")
        table = yaml.safe_load(S.CLASSIFIER_TABLE.read_text(encoding="utf-8"))
        self.model = FakeModel(tuple(table["labels"]), 0.7)
        monkeypatch.setattr(S, "CLASSIFIER_LOADER", lambda _config: self.model)
        monkeypatch.setattr(S, "IMAGE_LOADER", lambda path: path.name)
        monkeypatch.setenv("CHESTXPG_HASH_KEY", KEY)

    @staticmethod
    def _config(tmp: Path) -> dict[str, Any]:
        from chestxpg.models import TextRole

        return {
            "vlm": {
                "family": "qwen2.5-vl",
                "model_id": "Qwen/Qwen2.5-VL-7B-Instruct",
                "revision": "f" * 40,
            },
            "roles": {role.value: "vlm" for role in TextRole},
            "classifier": {
                "library": "torchxrayvision",
                "weights": "densenet121-res224-all",
                "weights_file": "weights.pt",
                "weights_sha256": "0" * 64,
                "weights_dir": str(tmp / "weights"),
                "device": "cpu",
            },
        }

    def args(self, *extra: str) -> list[str]:
        return [
            "--config",
            str(self.config),
            "--manifest-dir",
            str(self.manifests),
            "--jpg-dir",
            str(self.jpg),
            *extra,
        ]


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Setup:
    return Setup(tmp_path, monkeypatch)


def test_reads_every_pilot_image_and_prints_one_row_per_table_label(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert S.main(setup.args("--json")) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["split"] == "PILOT"
    assert summary["studies"] == len(setup.pilot)
    assert len(setup.model.images) == len(setup.pilot)
    assert {c["label"] for c in summary["labels"]} == set(setup.model.labels)
    for c in summary["labels"]:
        # a two-study PILOT has fewer than ten positives everywhere and nothing to share: 0.5
        assert c["threshold"] == 0.5
        assert c["reason"].startswith("shared")
        assert c["flagged_at_placeholder"] == len(setup.pilot)


def test_prints_no_study_id_hash_or_path(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    assert S.main(setup.args()) == 0
    out = capsys.readouterr().out
    for row in setup.pilot:
        for value in (row.study_id, row.study_hash, row.subject_id, row.dicom_id, row.image_path):
            assert value not in out
    assert str(setup.jpg) not in out


def test_refuses_a_manifest_whose_hashes_do_not_match_the_key(
    setup: Setup, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CHESTXPG_HASH_KEY", "another-key")
    assert S.main(setup.args()) == 2
    assert "does not match the key" in capsys.readouterr().err
    assert setup.model.images == []


def test_refuses_a_missing_image(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    (setup.jpg / setup.pilot[1].image_path).unlink()
    assert S.main(setup.args()) == 2
    assert "manifest line 3 is missing" in capsys.readouterr().err


def test_refuses_a_configuration_without_a_classifier(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    config = yaml.safe_load(setup.config.read_text(encoding="utf-8"))
    del config["classifier"]
    setup.config.write_text(yaml.safe_dump(config), encoding="utf-8")
    assert S.main(setup.args()) == 2
    assert "no classifier" in capsys.readouterr().err


def test_refuses_a_classifier_without_a_table_label(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.model.labels = setup.model.labels[1:]
    assert S.main(setup.args()) == 2
    assert "no output for the table labels" in capsys.readouterr().err
