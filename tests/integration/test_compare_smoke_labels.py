"""scripts/compare_smoke_labels.py: a one-off sanity check of the smoke runs against the
public NIH ChestX-ray14 labels (decision 0017 amendment 2026-11-13). It finds each smoke
image's NIH file by content, reads its labels, and prints them next to arm D's and arm A's
findings, then counts per concept. It reads public data only, writes nothing and changes no
prompt. Here the images and labels are synthetic and the runs come from scripted backends."""

import csv
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.enums import Assertion, RegionStatus, Side
from chestxpg.models import TextRole
from chestxpg.state import Report, ReportSentence, SentenceKind
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.smoke import ScriptedSmokeBackends
from tests.unit.executor.runners.conftest import entry, state_with

pytestmark = pytest.mark.integrity

VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
A = Assertion
NIH_COLUMNS = ["Image Index", "Finding Labels", "Follow-up #", "Patient ID", "View Position"]


def _load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def script() -> Any:
    return _load("compare_smoke_labels")


class Kaggle:
    """A session's folders: the smoke images (renamed copies), the NIH tree they came from,
    its labels file and the smoke runs."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.images = tmp / "smoke_images"
        self.nih = tmp / "nih" / "images_001" / "images"
        self.images.mkdir(parents=True)
        self.nih.mkdir(parents=True)
        for n, name in enumerate(["00000001_000.png", "00000002_000.png"], start=1):
            content = f"synthetic radiograph {n}".encode()
            (self.nih / name).write_bytes(content)
            (self.images / f"image_{n:02d}.png").write_bytes(content)
        # the same size as image_01, other bytes: found by size, told apart by hash
        (self.nih / "00000003_000.png").write_bytes(b"synthetic radiograph 9")
        self.labels = tmp / "nih" / "Data_Entry_2017.csv"
        self.write_labels(
            [
                ["00000001_000.png", "Cardiomegaly|Effusion", "0", "1", "PA"],
                ["00000002_000.png", "No Finding", "0", "2", "PA"],
                ["00000003_000.png", "Hernia", "0", "3", "AP"],
            ]
        )
        self.runs = tmp / "smoke-runs"
        self.smoke(self.runs)

    def write_labels(self, rows: list[list[str]], header: list[str] = NIH_COLUMNS) -> None:
        with self.labels.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(rows)

    def smoke(self, out: Path, *extra: str, stamp: str | None = None) -> None:
        """The smoke script on scripted backends; `stamp` fixes its runs' time stamp."""
        smoke = _load("smoke_test_models")
        smoke.REPO_ROOT = self.tmp / "repo"
        smoke.BACKEND_FACTORY = lambda _, templates, *__: ScriptedSmokeBackends(
            VOCAB, templates=templates
        )
        if stamp is not None:
            smoke._stamp = lambda: stamp
        config = self.tmp / "models.yaml"
        vlm = {"family": "qwen2.5-vl", "model_id": "Qwen/Qwen2.5-VL-7B-Instruct"}
        roles = {role.value: "vlm" for role in TextRole}
        config.write_text(
            yaml.safe_dump({"vlm": {**vlm, "revision": "f" * 40}, "roles": roles}),
            encoding="utf-8",
        )
        args = ["--images", str(self.images), "--config", str(config), "--out", str(out)]
        assert smoke.main([*args, *extra]) == 0

    def args(self, *extra: str) -> list[str]:
        return [
            "--images",
            str(self.images),
            "--labels",
            str(self.labels),
            "--nih-images",
            str(self.tmp / "nih"),
            "--runs",
            str(self.runs),
            *extra,
        ]


@pytest.fixture
def kaggle(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Kaggle:
    setup = Kaggle(tmp_path)
    capsys.readouterr()  # the smoke runs' own printout
    return setup


def test_each_image_is_shown_with_its_nih_file_labels_and_both_arms(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str]
) -> None:
    assert script.main(kaggle.args()) == 0

    lines = capsys.readouterr().out.splitlines()
    first = next(line for line in lines if line.startswith("image_01"))
    second = next(line for line in lines if line.startswith("image_02"))
    assert first.split()[1] == "00000001_000.png"
    assert "Cardiomegaly, Effusion" in first
    assert second.split()[1] == "00000002_000.png"
    assert "No Finding" in second
    # the scripted runs read every region as normal and arm A names no concept
    assert first.split()[-4:] == ["-", "-", "-", "-"]


def test_the_counts_map_nih_labels_to_concepts_and_say_so(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str]
) -> None:
    script.main(kaggle.args())

    text = capsys.readouterr().out
    assert "SANITY CHECK ONLY" in text and "not an evaluation" in text
    assert "Effusion -> PLEURAL_EFFUSION" in text
    counts = {line.split()[0]: line.split()[1:] for line in text.splitlines() if line}
    # NIH, then D reads, D report, D possible and A text: on NIH-labelled images / the others
    assert counts["PLEURAL_EFFUSION"] == ["1", "0/0", "0/0", "0/0", "0/0"]
    assert counts["CARDIOMEGALY"] == ["1", "0/0", "0/0", "0/0", "0/0"]
    assert counts["ENLARGED_CARDIOMEDIASTINUM"] == ["-", "0", "0", "0", "0"]  # no NIH label
    assert 'D possible: the concepts of its "Possible ..." sentences' in text
    assert str(kaggle.tmp) not in text  # run and file names only, never paths


def test_calls_are_counted_on_labelled_images_and_on_the_others(script: Any) -> None:
    """A labelled concept's cells are the images called that NIH labels with it, then those
    it does not; a concept without an NIH label counts the images called."""
    nih = {"a": ["Cardiomegaly"], "b": ["No Finding"], "c": ["Effusion"]}
    found = {
        "a": ({"CARDIOMEGALY"}, {"CARDIOMEGALY"}, set(), set()),
        "b": ({"CARDIOMEGALY", "ENLARGED_CARDIOMEDIASTINUM"}, {"CARDIOMEGALY"}, set(), set()),
        "c": (set(), set(), {"PLEURAL_EFFUSION"}, {"PLEURAL_EFFUSION"}),
    }

    rows = {row[0]: row[1:] for row in script.count_rows(VOCAB, ["a", "b", "c"], nih, found)}

    assert rows["concept"] == ["NIH", "D reads", "D report", "D possible", "A text"]
    assert rows["CARDIOMEGALY"] == ["1", "1/1", "1/1", "0/0", "0/0"]
    assert rows["PLEURAL_EFFUSION"] == ["1", "0/0", "0/0", "1/0", "1/0"]
    assert rows["ENLARGED_CARDIOMEDIASTINUM"] == ["-", "1", "0", "0", "0"]


def test_the_header_names_the_runs_and_the_vlm(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str]
) -> None:
    assert script.main(kaggle.args()) == 0

    text = capsys.readouterr().out
    assert "vlm: fake-model" in text  # the scripted backends' model, from arm D's manifest
    assert "on NIH-labelled images / on the others" in text
    assert "quality flags: advisory" in text  # the smoke script's default, from the manifest


def _runs_with(kaggle: Kaggle, name: str, *extra: str) -> list[str]:
    runs = kaggle.tmp / name
    kaggle.smoke(runs, "--arms", "D,A", *extra)
    args = kaggle.args()
    args[args.index("--runs") + 1] = str(runs)
    return args


def test_the_header_names_the_quality_flags_mode_arm_d_ran_with(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str]
) -> None:
    args = _runs_with(kaggle, "hedge-runs", "--quality-flags", "hedge")
    capsys.readouterr()

    assert script.main(args) == 0
    assert "quality flags: hedge" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("config", "said"),
    [
        ({"quality_flags_ignored": True}, "quality flags: ignored (diagnostic run)"),
        ({}, "quality flags: not recorded"),
    ],
)
def test_the_header_reads_an_older_run_s_manifest(
    script: Any,
    kaggle: Kaggle,
    capsys: pytest.CaptureFixture[str],
    config: dict[str, Any],
    said: str,
) -> None:
    """Runs before the mode was recorded: ignored by the earlier diagnostic, or not recorded
    (they hedged)."""
    args = _runs_with(kaggle, "older-runs")
    (run_dir,) = (kaggle.tmp / "older-runs").glob("smoke-D-*")
    path = run_dir / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    del manifest["config"]["quality_flags"]
    manifest["config"].update(config)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    capsys.readouterr()

    assert script.main(args) == 0
    assert said in capsys.readouterr().out


# ---------------------------------------------------------------------------
# which runs (decision 0020 amendment 2026-11-20)
# ---------------------------------------------------------------------------


def _arm_d_run(text: str) -> str:
    line = next(line for line in text.splitlines() if line.startswith("arm D run: "))
    return line.removeprefix("arm D run: ").split(";")[0]


def test_a_set_chooses_that_template_set_s_run(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str]
) -> None:
    kaggle.smoke(kaggle.runs, "--template-sets", "V3,V4", "--arms", "D")
    capsys.readouterr()

    for name in ("V3", "V4"):
        assert script.main(kaggle.args("--set", name)) == 0
        assert _arm_d_run(capsys.readouterr().out).startswith(f"smoke-D-{name}-")


def test_the_latest_run_is_the_newest_not_the_last_by_name(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str]
) -> None:
    """A named set's run sorts after an unnamed one by name ("V" after a digit)."""
    runs = kaggle.tmp / "other-runs"
    kaggle.smoke(runs, "--template-sets", "V4", "--arms", "D", stamp="20000101T000000Z")
    kaggle.smoke(runs, "--arms", "D", stamp="20300101T000000Z")
    capsys.readouterr()
    args = kaggle.args()
    args[args.index("--runs") + 1] = str(runs)

    assert script.main(args) == 0
    assert _arm_d_run(capsys.readouterr().out) == "smoke-D-20300101T000000Z"


def test_a_set_without_a_run_is_refused(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str]
) -> None:
    assert script.main(kaggle.args("--set", "V9")) == 2
    assert "smoke-D-V9-" in capsys.readouterr().err


def test_every_mapped_concept_is_in_the_vocabulary(script: Any) -> None:
    assert set(script.NIH_TO_CONCEPT.values()) <= set(VOCAB.active_concept_ids())


def test_an_image_named_as_in_nih_needs_no_search(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str]
) -> None:
    for n, name in enumerate(["00000001_000.png", "00000002_000.png"], start=1):
        (kaggle.images / f"image_{n:02d}.png").rename(kaggle.images / name)
    args = [a for a in kaggle.args() if a != str(kaggle.tmp / "nih")]
    args.remove("--nih-images")

    assert script.main(args) == 0
    assert "Cardiomegaly, Effusion" in capsys.readouterr().out


def test_an_image_not_found_in_nih_is_shown_as_such(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str]
) -> None:
    (kaggle.nih / "00000002_000.png").unlink()

    assert script.main(kaggle.args()) == 0
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("image_02"))
    assert "not found" in line


def test_a_labels_file_that_is_not_nih_s_is_refused(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str]
) -> None:
    kaggle.write_labels([["1", "2", "3"]], header=["subject_id", "study_id", "Cardiomegaly"])

    assert script.main(kaggle.args()) == 2
    assert "Image Index" in capsys.readouterr().err


@pytest.mark.parametrize("which", ["--images", "--labels", "--nih-images", "--runs"])
def test_a_path_that_names_mimic_is_refused(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str], which: str
) -> None:
    args = kaggle.args()
    args[args.index(which) + 1] = str(kaggle.tmp / "mimic-cxr")

    assert script.main(args) == 2
    assert "public" in capsys.readouterr().err


def test_a_folder_without_smoke_runs_is_refused(
    script: Any, kaggle: Kaggle, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    args = kaggle.args()
    args[args.index("--runs") + 1] = str(tmp_path / "smoke_images")

    assert script.main(args) == 2
    assert "smoke-D" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# what each arm found
# ---------------------------------------------------------------------------


def test_arm_d_s_reads_and_report_are_counted_apart(script: Any) -> None:
    """Reads: every concept a read or answer asserted present (definite or probable). Report:
    the concepts its finding sentences state present; possible: those of its sentences that
    state indeterminate ("Possible ..."). Indeterminate is no read."""
    heart = entry("e1", "CARDIOMEGALY", A.PRESENT_DEFINITE, "heart", Side.NA)
    lung = entry("e2", "CONSOLIDATION", A.PRESENT_PROBABLE, "lung_left", Side.LEFT)
    pleura = entry("e3", "PLEURAL_EFFUSION", A.INDETERMINATE, "pleura", Side.BILATERAL)
    absent = entry("e4", "PNEUMOTHORAX", A.ABSENT, "pleura", Side.NA)
    report = Report(
        text="Cardiomegaly. No pneumothorax.",
        version=1,
        sentences=[
            ReportSentence(text="Cardiomegaly.", entry_ids=["e1"], kind=SentenceKind.FINDING),
            ReportSentence(
                text="Probable left consolidation.", entry_ids=["e2"], kind=SentenceKind.FINDING
            ),
            ReportSentence(
                text="Possible bilateral pleural effusion.",
                entry_ids=["e3"],
                kind=SentenceKind.FINDING,
            ),
            ReportSentence(text="No pneumothorax.", entry_ids=["e4"], kind=SentenceKind.NEGATIVE),
        ],
    )
    state = state_with(
        {"heart": RegionStatus.ASSESSED}, [heart, lung, pleura, absent], report=report
    )

    reads, reported, possible = script.graph_concepts(state)

    assert reads == {"CARDIOMEGALY", "CONSOLIDATION"}
    assert reported == {"CARDIOMEGALY", "CONSOLIDATION"}
    assert possible == {"PLEURAL_EFFUSION"}


def test_a_sentence_states_the_least_certain_of_its_entries(script: Any) -> None:
    """As the writer writes it: a sentence citing a definite and an indeterminate entry says
    "Possible ..."."""
    right = entry("e1", "CONSOLIDATION", A.PRESENT_DEFINITE, "lung_right", Side.RIGHT)
    unsided = entry("e2", "CONSOLIDATION", A.INDETERMINATE, "lung_right", Side.NA)
    sentence = ReportSentence(
        text="Possible right consolidation.", entry_ids=["e1", "e2"], kind=SentenceKind.FINDING
    )
    report = Report(text=sentence.text, version=1, sentences=[sentence])
    state = state_with({"lung_right": RegionStatus.ASSESSED}, [right, unsided], report=report)

    _, reported, possible = script.graph_concepts(state)

    assert (reported, possible) == (set(), {"CONSOLIDATION"})


def test_arm_a_s_text_is_matched_on_the_vocabulary_s_terms_outside_negated_sentences(
    script: Any,
) -> None:
    text = (
        "The heart is enlarged. There is a consolidative opacity in the left lower lobe. "
        "No pleural effusion or pneumothorax. A central venous catheter is in place."
    )

    found = script.text_concepts(text, VOCAB)

    # "heart is enlarged" and "catheter" are synonyms; the longest term wins, so
    # "consolidative opacity" is consolidation only; the negated sentence counts nothing
    assert found == {"CARDIOMEGALY", "CONSOLIDATION", "SUPPORT_DEVICE"}
