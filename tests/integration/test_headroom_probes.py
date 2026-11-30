"""scripts/headroom_probes.py (P1; spec v0.8 §10.5; researcher decision 2026-11-25, P1-design):
arm D's errors against the CheXpert labels, five seeded probes each, the four categories, and
the procedural share with its Wilson interval. Scripted backends; counts only."""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.backends.scripted import meta
from chestxpg.backends.types import VLMRequest, VLMResponse
from chestxpg.data import layout, pipeline
from chestxpg.data.readers import read_chexpert
from chestxpg.data.references import read_manifest
from chestxpg.data.strata import chexpert_label_columns
from chestxpg.enums import Assertion, Split
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.mimic import install_fixture
from tests.fakes.runs import scripted_run

pytestmark = pytest.mark.integrity

KEY = "synthetic-headroom-key"
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "headroom_probes", REPO_ROOT / "scripts" / "headroom_probes.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


S = _script()
A, P, U, N = Assertion.ABSENT, Assertion.PRESENT_DEFINITE, Assertion.INDETERMINATE, None


def _error(kind: str, reference: float | None = None) -> Any:
    return S.Error("a" * 64, "PLEURAL_EFFUSION", kind, reference)


# ---- the rules ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "reference", "answers", "category"),
    [
        ("missed_finding", 1.0, [P, P, P, P, A], "procedural"),
        ("missed_finding", 1.0, [A, A, A, A, P], "perception"),
        ("missed_finding", 1.0, [P, P, P, A, A], "uncertain"),  # split
        ("missed_finding", 1.0, [P, P, P, U, U], "uncertain"),  # indeterminate is neither
        ("false_finding", 0.0, [A, A, A, A, P], "procedural"),
        ("false_finding", None, [P, P, P, P, P], "perception"),
        ("missed_finding", -1.0, [P, P, P, P, P], "uncertain"),  # hedged reference
        ("missed_finding", 1.0, [P, P, P, N, N], "indeterminate"),  # 2 unusable
        ("missed_finding", -1.0, [N, N, P, P, P], "indeterminate"),  # unusable comes first
        ("missed_finding", 1.0, [P, P, P, P, N], "procedural"),  # 1 unusable: still 4 of 5
    ],
)
def test_the_categories_follow_section_10_5(
    kind: str, reference: float | None, answers: list[Any], category: str
) -> None:
    assert S.classify(_error(kind, reference), answers).value == category


def test_the_wilson_interval() -> None:
    low, high = S.wilson(30, 100)
    assert 0.218 < low < 0.220 and 0.394 < high < 0.396
    assert S.wilson(0, 0) == (0.0, 1.0)
    assert S.wilson(0, 10)[0] == 0.0


def test_the_seed_is_fixed_per_study_concept_and_probe() -> None:
    seeds = {S.seed("a" * 64, "EDEMA", n) for n in range(1, 6)}
    assert len(seeds) == 5
    assert S.seed("a" * 64, "EDEMA", 1) == S.seed("a" * 64, "EDEMA", 1)
    assert S.seed("b" * 64, "EDEMA", 1) != S.seed("a" * 64, "EDEMA", 1)
    assert all(0 <= s < 2**32 for s in seeds)


def test_errors_are_false_and_missed_findings_against_the_labels() -> None:
    asserted = {"s1": frozenset({"PLEURAL_EFFUSION", "EDEMA"}), "s2": frozenset()}
    labels = {
        "s1": {"Pleural Effusion": 1.0, "Edema": 0.0},
        "s2": {"Pleural Effusion": -1.0, "Cardiomegaly": None},
    }
    errors = S.find_errors(asserted, labels, VOCAB)
    assert [(e.study_hash, e.concept, e.kind, e.reference) for e in errors] == [
        ("s1", "EDEMA", "false_finding", 0.0),
        ("s2", "PLEURAL_EFFUSION", "missed_finding", -1.0),
    ]


# ---- the script on the synthetic fixture ----------------------------------------------------


class AbsentVLM:
    """Answers every probe "absent", as JSON; records the requests."""

    def __init__(self) -> None:
        self.requests: list[VLMRequest] = []

    def query(self, request: VLMRequest) -> VLMResponse:
        self.requests.append(request)
        return VLMResponse(
            raw_output='{"assertion": "absent"}', parsed={"assertion": "absent"}, meta=meta()
        )


class Setup:
    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        dirs = install_fixture(tmp / "data")
        self.jpg = dirs.jpg
        self.manifests = tmp / "manifests"
        pipeline.prepare(
            dirs.jpg, dirs.reports, self.manifests, VOCAB, seed=13,
            hash_key=KEY.encode(), pilot_size=2, confirm_size=2,
        )  # fmt: skip
        self.rows = read_manifest(self.manifests / "manifest_pilot.csv")
        for row in self.rows:
            image = self.jpg / row.image_path
            image.parent.mkdir(parents=True, exist_ok=True)
            image.write_bytes(f"synthetic image of {row.study_hash}".encode())
        self.run = scripted_run(tmp / "runs", [r.study_hash for r in self.rows], split=Split.PILOT)
        self.config = tmp / "models.yaml"
        self.config.write_text("{}", encoding="utf-8")
        self.out = tmp / "probes"
        self.vlm = AbsentVLM()
        monkeypatch.setattr(S, "BACKEND_FACTORY", lambda *a: type("B", (), {"vlm": self.vlm})())
        monkeypatch.setattr(S.BackendsConfig, "from_file", staticmethod(lambda path: None))
        monkeypatch.setenv("CHESTXPG_HASH_KEY", KEY)

    def args(self, *extra: str) -> list[str]:
        return [
            "--run", str(self.run), "--config", str(self.config), "--out", str(self.out),
            "--manifest-dir", str(self.manifests), "--jpg-dir", str(self.jpg), *extra,
        ]  # fmt: skip

    def expected_errors(self) -> list[Any]:
        from chestxpg.diagnostics import round_counts
        from chestxpg.tracing import load_run

        counts = round_counts(load_run(self.run), VOCAB, copy_at=3).studies
        asserted = {s: c.present | c.indeterminate for s, c in counts.items()}
        columns = sorted(chexpert_label_columns(VOCAB))
        by_id = {
            r.study_id: r.labels for r in read_chexpert(self.jpg / layout.CHEXPERT_FILE, columns)
        }
        labels = {r.study_hash: by_id[r.study_id] for r in self.rows}
        errors: list[Any] = S.find_errors(asserted, labels, VOCAB)
        return errors


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Setup:
    return Setup(tmp_path, monkeypatch)


def test_every_error_gets_five_seeded_probes_and_a_category(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    errors = setup.expected_errors()
    assert errors, "the fixture gives at least one error"
    assert S.main(setup.args("--json")) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["studies"] == len(setup.rows)
    assert summary["errors"] == len(errors)
    assert len(setup.vlm.requests) == 5 * len(errors)
    first = setup.vlm.requests[:5]
    assert {r.template_id for r in first} == {f"probe:{errors[0].concept}"}
    assert [r.decoding.seed for r in first] == [
        S.seed(errors[0].study_hash, errors[0].concept, n) for n in range(1, 6)
    ]
    assert all(r.decoding.temperature == 0.7 and r.crop is None for r in first)
    # every probe says absent: false findings are procedural, missed ones perception (or
    # uncertain under a hedged reference)
    expected = {
        "procedural": sum(e.kind == "false_finding" for e in errors),
        "perception": sum(e.kind == "missed_finding" and e.reference != -1.0 for e in errors),
        "uncertain": sum(e.kind == "missed_finding" and e.reference == -1.0 for e in errors),
        "indeterminate": 0,
    }
    assert summary["categories"] == expected
    assert summary["procedural_share"] == pytest.approx(expected["procedural"] / len(errors))
    logged = (setup.out / "headroom_probes.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(logged) == 5 * len(errors)


def test_prints_no_study_id_hash_or_path(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    assert S.main(setup.args()) == 0
    out = capsys.readouterr().out
    assert "procedural share" in out and "threshold 0.30" in out
    for row in setup.rows:
        assert row.study_id not in out and row.study_hash not in out
    assert str(setup.jpg) not in out


def test_refuses_an_output_folder_inside_the_repository(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup.args()
    args[args.index("--out") + 1] = str(REPO_ROOT / "local" / "probes")
    assert S.main(args) == 2
    assert "inside the repository" in capsys.readouterr().err


def test_refuses_a_manifest_whose_hashes_do_not_match_the_key(
    setup: Setup, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CHESTXPG_HASH_KEY", "another-key")
    assert S.main(setup.args()) == 2
    assert "does not match the key" in capsys.readouterr().err
    assert setup.vlm.requests == []


# ---- the control on true positives (P1-control) ----------------------------------------------


@pytest.mark.parametrize(
    ("answers", "category"),
    [
        ([P, P, P, P, A], "confirmed"),
        ([A, A, A, A, P], "rejected"),
        ([P, P, P, A, A], "split"),
        ([P, P, P, U, A], "split"),
        ([P, P, P, N, N], "indeterminate"),
    ],
)
def test_the_control_categories(answers: list[Any], category: str) -> None:
    assert S.classify_control(answers).value == category


def test_true_positives_are_assertions_with_a_positive_label_only() -> None:
    asserted = {"s1": frozenset({"PLEURAL_EFFUSION", "EDEMA", "CARDIOMEGALY"})}
    labels = {"s1": {"Pleural Effusion": 1.0, "Edema": -1.0, "Cardiomegaly": 0.0}}
    found = S.find_true_positives(asserted, labels, VOCAB)
    assert [(e.concept, e.kind) for e in found] == [("PLEURAL_EFFUSION", "true_positive")]


def test_the_control_probes_true_positives_and_applies_the_rule(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert S.main(setup.args("--control", "--json")) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["control"] is True
    assert len(setup.vlm.requests) == 5 * summary["true_positives"]
    # every probe says absent: nothing is confirmed, so the probe does not discriminate
    assert summary["categories"]["confirmed"] == 0
    assert summary["discriminates"] is False
    assert summary["control_threshold"] == 0.5


# ---- TEST and the seeded sample (pre-registration A-0 v1.0 §9 item 7) -----------------------


def _errors(n: int) -> list[Any]:
    return [
        S.Error(hashlib.sha256(str(i).encode()).hexdigest(), "EDEMA", "false_finding", 1.0)
        for i in range(n)
    ]


def test_the_sample_is_seeded_sized_and_in_order() -> None:
    errors = _errors(30)
    chosen = S.sample_errors(errors, 10, 20261130)
    assert len(chosen) == 10
    assert chosen == S.sample_errors(errors, 10, 20261130)
    assert chosen != S.sample_errors(errors, 10, 1)
    positions = [errors.index(e) for e in chosen]
    assert positions == sorted(positions)
    assert S.sample_errors(errors, 50, 1) == errors


def test_test_split_with_a_sample(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    setup = Setup(tmp_path, monkeypatch)
    rows = read_manifest(setup.manifests / "manifest_test.csv")
    for row in rows:
        image = setup.jpg / row.image_path
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(f"synthetic image of {row.study_hash}".encode())
    run = scripted_run(tmp_path / "test_runs", [r.study_hash for r in rows], split=Split.TEST)
    args = setup.args("--split", "TEST", "--sample", "1", "--json")
    args[args.index("--run") + 1] = str(run)
    assert S.main(args) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["sampling"]["split"] == "TEST"
    assert summary["sampling"]["sample"] == 1
    assert summary["errors"] == min(1, summary["sampling"]["found"])
    assert len(setup.vlm.requests) == 5 * summary["errors"]


def test_a_run_on_another_split_is_refused(setup: Setup) -> None:
    assert S.main(setup.args("--split", "TEST")) == 2


@pytest.mark.parametrize("split", ["CONFIRM", "POOL", "nope"])
def test_only_pilot_and_test(setup: Setup, split: str) -> None:
    assert S.main(setup.args("--split", split)) == 2
