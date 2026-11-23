"""scripts/pilot_counts.py (task 3d C3; researcher decisions 2026-11-23 O2, O3): the judging
counts of a template round, without evaluators. Per concept, the studies whose final evidence
holds it present or indeterminate, next to the studies whose CheXpert label (positive or
uncertain) names it; list copying per region read; not-assessed regions; not_seen items;
guidance and controller counts. Counts only: never IDs, hashes, text or paths."""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data import layout, pipeline
from chestxpg.data.readers import read_chexpert
from chestxpg.data.references import read_manifest
from chestxpg.data.strata import chexpert_label_columns
from chestxpg.enums import Split
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.mimic import SENTINEL, DataDirs, install_fixture
from tests.fakes.runs import scripted_run

pytestmark = pytest.mark.integrity

RUN_KEY = "synthetic-run-key"
KEY_VARIABLE = "CHESTXPG_HASH_KEY"
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "pilot_counts", REPO_ROOT / "scripts" / "pilot_counts.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _finding(region: str, concept: str, assertion: str, side: str = "n/a") -> dict[str, Any]:
    return {
        "region": region,
        "concept": concept,
        "assertion": assertion,
        "side": side,
        "zone": "n/a",
    }


def _yes_no(region: str) -> list[dict[str, Any]]:
    return [
        {"region": region, "concept": c, "answer": "absent"}
        for c in VOCAB.question_set(region).yes_no_concepts
    ]


class Setup:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.repo = tmp / "repo"
        self.repo.mkdir()
        self.dirs: DataDirs = install_fixture(tmp / "data")
        pipeline.prepare(
            self.dirs.jpg,
            self.dirs.reports,
            tmp / "manifests",
            VOCAB,
            seed=11,
            hash_key=RUN_KEY.encode(),
            pilot_size=2,
            confirm_size=2,
        )
        self.manifest = tmp / "manifests" / "manifest_pilot.csv"
        self.rows = read_manifest(self.manifest)
        first = self.rows[0].study_hash
        # the first study: three lung findings with one assertion (list copying), one not_seen
        # item, and a heart finding; the second study reads normally
        reads = {
            first: {
                "lung_right": {
                    "findings": [
                        _finding("lung_right", "ATELECTASIS", "indeterminate", "right"),
                        _finding("lung_right", "EDEMA", "indeterminate", "right"),
                        _finding("lung_right", "LUNG_OPACITY", "indeterminate", "right"),
                        {"region": "lung_right", "concept": "LUNG_LESION", "assertion": "not_seen"},
                        # one concept answered twice: indeterminate and not_seen (a conflict)
                        {"region": "lung_right", "concept": "ATELECTASIS", "assertion": "not_seen"},
                    ],
                    "yes_no": _yes_no("lung_right"),
                },
                "heart": {
                    "findings": [
                        _finding("heart", "ENLARGED_CARDIOMEDIASTINUM", "present_definite")
                    ],
                    "yes_no": _yes_no("heart"),
                },
            }
        }
        self.run = scripted_run(
            tmp / "runs", [r.study_hash for r in self.rows], split=Split.PILOT, reads=reads
        )

    def args(self, *extra: str) -> list[str]:
        return [
            "--run", str(self.run),
            "--manifest", str(self.manifest),
            "--jpg-dir", str(self.dirs.jpg),
            "--vocab", str(SPEC_VOCAB_PATH),
            *extra,
        ]  # fmt: skip

    def main(self, *extra: str) -> int:
        script = _script()
        script.REPO_ROOT = self.repo
        code: int = script.main(self.args(*extra))
        return code


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Setup:
    monkeypatch.setenv(KEY_VARIABLE, RUN_KEY)
    return Setup(tmp_path)


def _counts(setup: Setup, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    assert setup.main("--json") == 0
    data: dict[str, Any] = json.loads(capsys.readouterr().out)
    return data


def _references(setup: Setup) -> dict[str, int]:
    """The fixture's CheXpert labels for the run's studies: positive or uncertain."""
    columns = sorted(chexpert_label_columns(VOCAB))
    rows = read_chexpert(setup.dirs.jpg / layout.CHEXPERT_FILE, columns)
    studies = {r.study_id for r in setup.rows}
    by_study = {r.study_id: r.labels for r in rows if r.study_id in studies}
    out: dict[str, int] = {}
    for concept_id in VOCAB.active_concept_ids():
        label = VOCAB.concept(concept_id).chexpert_label
        if label:
            out[concept_id] = sum(labels.get(label) in (1.0, -1.0) for labels in by_study.values())
    return out


def test_per_concept_counts_sit_next_to_the_reference_labels(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    counts = _counts(setup, capsys)

    assert counts["studies"] == 2
    concepts = counts["concepts"]
    assert concepts["ENLARGED_CARDIOMEDIASTINUM"]["present"] == 1
    assert concepts["ATELECTASIS"]["indeterminate"] == 1
    assert concepts["ATELECTASIS"]["present"] == 0
    assert {c: v["reference"] for c, v in concepts.items()} == _references(setup)


def test_list_copying_is_counted_per_region_read(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    """Three or more findings of one read with one assertion (researcher decision O3)."""
    copying = _counts(setup, capsys)["list_copying"]

    assert copying["assess_lung_right"] == {"reads": 2, "copied": 1}
    assert copying["assess_heart"] == {"reads": 2, "copied": 0}


def test_not_seen_items_and_not_assessed_regions_are_counted(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    counts = _counts(setup, capsys)

    assert counts["not_seen"] == {"ATELECTASIS": 1, "LUNG_LESION": 1}
    assert set(counts["not_assessed"]) == set(VOCAB.region_ids())
    assert all(n == 0 for n in counts["not_assessed"].values())


def test_a_concept_answered_both_not_seen_and_seen_in_one_read_is_a_conflict(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    """The parser keeps the seen answer and drops the not_seen item; the count shows how often
    one read answers a concept both ways (task 3d iteration 2)."""
    counts = _counts(setup, capsys)

    assert counts["not_seen_conflicts"] == {"ATELECTASIS": 1}


def test_the_text_output_lists_the_conflicts(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert setup.main() == 0

    assert "not_seen conflicts" in capsys.readouterr().out


def test_guidance_counts_are_given(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    guidance = _counts(setup, capsys)["guidance"]

    assert set(guidance) == {"calls", "discarded", "suggestion_line", "invalid_choice"}
    assert all(isinstance(n, int) and n >= 0 for n in guidance.values())


def test_the_text_output_holds_no_id_hash_text_or_path(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert setup.main() == 0

    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "ENLARGED_CARDIOMEDIASTINUM" in text and "assess_lung_right" in text
    assert SENTINEL not in text and str(setup.tmp) not in text
    for row in setup.rows:
        assert row.study_hash not in text and row.study_id not in text
        assert row.subject_id not in text


def test_a_run_study_missing_from_the_manifest_is_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    other = setup.tmp / "manifests" / "manifest_confirm.csv"

    script = _script()
    script.REPO_ROOT = setup.repo
    args = setup.args()
    args[args.index("--manifest") + 1] = str(other)

    assert script.main(args) == 1
    assert "not in the manifest" in capsys.readouterr().err


def test_another_key_is_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY_VARIABLE, "another-key")

    assert setup.main() == 1
    assert "does not match the key" in capsys.readouterr().err


def test_a_copy_threshold_below_two_is_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert setup.main("--copy-at", "1") == 1
    assert "copy_at" in capsys.readouterr().err
