"""scripts/score_reports.py on synthetic report pairs (decision 0015): it reads generated and
reference texts from local files, checks each checkpoint against its pin before loading a
model, writes per-study scores and summary counts outside the repository, and prints counts
only. The model loaders are replaced by stubs; the real ones load nothing yet."""

import hashlib
import importlib.util
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from chestxpg.evaluation import (
    AdapterUnavailable,
    LabelTables,
    LabelValue,
    StubCheXbertModel,
    StubGreenModel,
    StubRadGraphModel,
    checkpoint_sha256,
)
from chestxpg.vocab import load_vocabulary
from tests.conftest import FIXTURES_DIR, REPO_ROOT

pytestmark = pytest.mark.integrity

VOCAB_PATH = FIXTURES_DIR / "vocab" / "evaluation.yaml"
TABLES = LabelTables.from_vocabulary(load_vocabulary(VOCAB_PATH))
SENTINEL = "zzsentinel"
H1, H2 = f"{1:064x}", f"{2:064x}"
GENERATED = {H1: f"{SENTINEL} gen one", H2: f"{SENTINEL} gen two"}
REFERENCE = {H1: f"{SENTINEL} ref one", H2: f"{SENTINEL} ref two"}

GREEN_OUTPUT = """[Clinically Significant Errors]:
(a) False report of a finding in the candidate: 1. One.
(b) Missing a finding present in the reference: 1. Two.
(c) Misidentification of a finding's anatomic location/position: 0.
(d) Misassessment of the severity of a finding: 0.
(e) Mentioning a comparison that isn't in the reference: 2. Three; four.
(f) Omitting a comparison detailing a change from a prior study: 0.
"""


def _labels(**values: str) -> dict[str, LabelValue]:
    return {name: LabelValue(values.get(name[-1], "blank")) for name in TABLES.all_labels}


CHEXBERT_TABLE = {
    GENERATED[H1]: _labels(A="positive"),
    REFERENCE[H1]: _labels(A="positive"),
    GENERATED[H2]: _labels(B="uncertain"),
    REFERENCE[H2]: _labels(C="positive"),
}


def _stub_loaders(calls: list[str]) -> dict[str, Callable[[Path], Any]]:
    def loader(name: str, model: Any) -> Callable[[Path], Any]:
        def load(path: Path) -> Any:
            calls.append(name)
            return model

        return load

    return {
        "chexbert": loader("chexbert", StubCheXbertModel(CHEXBERT_TABLE, TABLES.all_labels)),
        "radgraph": loader("radgraph", StubRadGraphModel({})),
        "green": loader("green", StubGreenModel({(REFERENCE[H2], GENERATED[H2]): GREEN_OUTPUT})),
    }


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "score_reports", REPO_ROOT / "scripts" / "score_reports.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_jsonl(path: Path, texts: dict[str, str]) -> Path:
    lines = [json.dumps({"study_hash": h, "text": t}) for h, t in texts.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


class Setup:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.repo = tmp_path / "repo"
        self.repo.mkdir()
        inputs = tmp_path / "inputs"
        inputs.mkdir()
        self.generated = _write_jsonl(inputs / "generated.jsonl", GENERATED)
        self.reference = _write_jsonl(inputs / "reference.jsonl", REFERENCE)
        models = tmp_path / "models"
        (models / "green").mkdir(parents=True)
        self.chexbert = models / "chexbert.pth"
        self.chexbert.write_bytes(b"synthetic chexbert")
        self.radgraph = models / "radgraph.tar.gz"
        self.radgraph.write_bytes(b"synthetic radgraph")
        self.green = models / "green"
        (self.green / "model.safetensors").write_bytes(b"synthetic green")
        self.calls: list[str] = []

    def args(self, out: Path, *extra: str, evaluators: str | None = None) -> list[str]:
        args = [
            "--generated", str(self.generated),
            "--reference", str(self.reference),
            "--out", str(out),
            "--vocab", str(VOCAB_PATH),
            "--chexbert-checkpoint", str(self.chexbert),
            "--chexbert-revision", "rev-c",
            "--chexbert-sha256", checkpoint_sha256(self.chexbert),
            "--radgraph-checkpoint", str(self.radgraph),
            "--radgraph-source", "rrg-scorers",
            "--radgraph-revision", "rev-r",
            "--radgraph-sha256", checkpoint_sha256(self.radgraph),
            "--green-model", str(self.green),
            "--green-revision", "rev-g",
            "--green-sha256", checkpoint_sha256(self.green),
        ]  # fmt: skip
        if evaluators is not None:
            args += ["--evaluators", evaluators]
        return [*args, *extra]

    def main(self, args: list[str], *, stubs: bool = True) -> int:
        """The script with its repository root in the temporary directory."""
        script = _script()
        script.REPO_ROOT = self.repo
        if stubs:
            script.LOADERS = _stub_loaders(self.calls)
        code: int = script.main(args)
        return code


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path)


def _summary(out: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    return data


def _scores(out: Path) -> list[dict[str, Any]]:
    lines = (out / "scores.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


# ---------------------------------------------------------------------------
# a run
# ---------------------------------------------------------------------------


def test_a_run_writes_per_study_scores_for_every_evaluator(setup: Setup) -> None:
    out = setup.tmp / "out"

    assert setup.main(setup.args(out)) == 0

    scores = _scores(out)
    assert [(s["study_hash"], s["evaluator"]) for s in scores] == [
        (H1, "chexbert"),
        (H1, "radgraph"),
        (H1, "green"),
        (H2, "chexbert"),
        (H2, "radgraph"),
        (H2, "green"),
    ]
    chexbert_two = scores[3]
    assert chexbert_two["measures"]["primary.errors"] == 2  # false B, missed C
    assert chexbert_two["measures"]["sensitivity.errors"] == 1  # missed C only
    assert chexbert_two["measures"]["primary.false_findings.Label B"] == 1
    assert scores[5]["measures"]["significant_errors"] == 2  # (e) left out


def test_each_score_names_its_evaluator_version_and_checkpoint(setup: Setup) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    checkpoints = {s["evaluator"]: s["checkpoint_sha256"] for s in _scores(out)}

    assert checkpoints == {
        "chexbert": checkpoint_sha256(setup.chexbert),
        "radgraph": checkpoint_sha256(setup.radgraph),
        "green": checkpoint_sha256(setup.green),
    }
    assert all(s["version"] for s in _scores(out))


def test_the_summary_holds_counts_pins_and_input_hashes(setup: Setup) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    summary = _summary(out)

    assert summary["studies"] == 2
    assert summary["counts"]["chexbert"]["primary.errors"] == 2
    assert summary["counts"]["chexbert"]["primary.missed_findings.Label C"] == 1
    assert summary["counts"]["chexbert"]["primary_families.errors"] == 2
    assert summary["counts"]["green"]["significant_errors"] == 2
    assert summary["counts"]["green"]["unparsed"] == 0
    assert summary["counts"]["radgraph"] == {}  # F1 values are scores, not counts
    assert (
        summary["inputs"]["generated"]["sha256"]
        == hashlib.sha256(setup.generated.read_bytes()).hexdigest()
    )
    (chexbert,) = [e for e in summary["evaluators"] if e["name"] == "chexbert"]
    assert chexbert["checkpoint"]["revision"] == "rev-c"
    assert chexbert["checkpoint"]["source"]["repository"] == "StanfordAIMI/RRG_scorers"
    (radgraph,) = [e for e in summary["evaluators"] if e["name"] == "radgraph"]
    assert radgraph["checkpoint"]["source"]["path"] == "radgraph.tar.gz"
    assert summary["vocabulary"]["sha256"] == hashlib.sha256(VOCAB_PATH.read_bytes()).hexdigest()
    assert (
        summary["outputs"]["scores.jsonl"]
        == hashlib.sha256((out / "scores.jsonl").read_bytes()).hexdigest()
    )


def test_stub_models_mark_the_run_simulated(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    assert _summary(out)["simulated"] is True
    assert "SIMULATED" in capsys.readouterr().out


def test_the_script_prints_counts_only(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "studies scored: 2" in text
    assert "chexbert primary: false findings 1, missed findings 1, errors 2" in text
    assert SENTINEL not in text
    assert H1 not in text and H2 not in text
    assert str(setup.tmp) not in text
    assert checkpoint_sha256(setup.chexbert) not in text


def test_the_outputs_hold_no_report_text(setup: Setup) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    for path in out.iterdir():
        assert SENTINEL not in path.read_text(encoding="utf-8"), path.name


def test_the_same_inputs_give_identical_files(setup: Setup) -> None:
    one, two = setup.tmp / "one", setup.tmp / "two"
    setup.main(setup.args(one))
    setup.main(setup.args(two))

    for name in ("scores.jsonl", "summary.json"):
        assert (one / name).read_bytes() == (two / name).read_bytes()


def test_a_subset_of_evaluators_needs_only_their_arguments(setup: Setup) -> None:
    out = setup.tmp / "out"
    args = [
        "--generated", str(setup.generated),
        "--reference", str(setup.reference),
        "--out", str(out),
        "--vocab", str(VOCAB_PATH),
        "--evaluators", "chexbert",
        "--chexbert-checkpoint", str(setup.chexbert),
        "--chexbert-revision", "rev-c",
        "--chexbert-sha256", checkpoint_sha256(setup.chexbert),
    ]  # fmt: skip

    assert setup.main(args) == 0
    assert {s["evaluator"] for s in _scores(out)} == {"chexbert"}
    assert setup.calls == ["chexbert"]


# ---------------------------------------------------------------------------
# refusals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("inside", [".", "out", "a/b/out", "../repo/out", "a/../out"])
def test_an_output_directory_inside_the_repository_is_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str], inside: str
) -> None:
    assert setup.main(setup.args(setup.repo / inside)) == 2
    err = capsys.readouterr().err
    assert "repository" in err
    assert str(setup.tmp) not in err
    assert sorted(setup.repo.iterdir()) == []
    assert setup.calls == []


def test_a_relative_output_directory_is_resolved_first(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(setup.repo)

    assert setup.main(setup.args(Path("out"))) == 2
    assert sorted(setup.repo.iterdir()) == []


def test_a_link_into_the_repository_is_followed(setup: Setup) -> None:
    link = setup.tmp / "link"
    try:
        link.symlink_to(setup.repo, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            pytest.skip("this machine cannot make symbolic links")
        # Windows without the privilege for symbolic links: a junction, which needs none.
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(setup.repo)],
            check=True,
            capture_output=True,
        )

    assert setup.main(setup.args(link / "out")) == 2
    assert sorted(setup.repo.iterdir()) == []


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows paths ignore case")
def test_case_is_ignored_where_the_file_system_ignores_it(setup: Setup) -> None:
    assert setup.main(setup.args(Path(str(setup.repo).upper()) / "out")) == 2
    assert sorted(setup.repo.iterdir()) == []


def test_a_directory_beside_the_repository_with_a_similar_name_is_allowed(setup: Setup) -> None:
    assert setup.main(setup.args(setup.tmp / "repo-out")) == 0


def test_the_refusal_comes_before_reading_anything(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = str(setup.tmp / "missing.jsonl")
    args = ["--generated", missing, "--reference", missing, "--out", str(setup.repo / "out")]

    assert setup.main(args) == 2
    err = capsys.readouterr().err
    assert "repository" in err and "not found" not in err


def test_the_real_repository_is_refused(setup: Setup) -> None:
    """The script's own root, not a stand-in; the inputs do not exist, so nothing can be read
    or written whatever the script does."""
    out = REPO_ROOT / "zz_m1_scores"
    missing = str(setup.tmp / "missing.jsonl")

    code = _script().main(["--generated", missing, "--reference", missing, "--out", str(out)])

    assert code == 2
    assert not out.exists()


def test_existing_outputs_are_never_overwritten(setup: Setup) -> None:
    out = setup.tmp / "out"
    out.mkdir()
    (out / "summary.json").write_text("earlier", encoding="utf-8")

    assert setup.main(setup.args(out)) == 1
    assert (out / "summary.json").read_text(encoding="utf-8") == "earlier"
    assert not (out / "scores.jsonl").exists()


@pytest.mark.parametrize("missing", ["--chexbert-sha256", "--radgraph-source", "--green-model"])
def test_a_selected_evaluator_needs_all_its_arguments(
    setup: Setup, capsys: pytest.CaptureFixture[str], missing: str
) -> None:
    args = setup.args(setup.tmp / "out")
    at = args.index(missing)
    del args[at : at + 2]

    assert setup.main(args) == 2
    assert missing in capsys.readouterr().err
    assert setup.calls == []


def test_an_unknown_evaluator_is_refused(setup: Setup) -> None:
    with pytest.raises(SystemExit) as caught:
        setup.main(setup.args(setup.tmp / "out", evaluators="chexbert,bleu"))

    assert caught.value.code == 2


def test_a_checkpoint_that_does_not_match_its_pin_is_never_loaded(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    out = setup.tmp / "out"
    args = setup.args(out)  # pins the files as they are now
    setup.radgraph.write_bytes(b"changed after pinning")

    assert setup.main(args) == 1
    err = capsys.readouterr().err
    assert "radgraph" in err and "SHA-256" in err
    assert setup.calls == []
    assert not out.exists()


def test_without_the_optional_model_dependencies_the_script_stops(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    """The real loaders: no adapter can load weights yet (decision 0015, open question 1)."""
    out = setup.tmp / "out"

    assert setup.main(setup.args(out), stubs=False) == 2
    assert "optional" in capsys.readouterr().err
    assert not out.exists()


def test_the_real_loaders_raise_adapter_unavailable() -> None:
    script = _script()

    for load in script.LOADERS.values():
        with pytest.raises(AdapterUnavailable):
            load(Path("unused"))


# ---------------------------------------------------------------------------
# inputs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("not json\n", "line 1"),
        ('["a list"]\n', "line 1"),
        (json.dumps({"study_hash": H1}) + "\n", "line 1"),
        (json.dumps({"study_hash": H1, "text": SENTINEL, "extra": 1}) + "\n", "line 1"),
        (json.dumps({"study_hash": "70000001", "text": SENTINEL}) + "\n", "study_hash"),
        (json.dumps({"study_hash": H1 + "\n", "text": SENTINEL}) + "\n", "study_hash"),
        (json.dumps({"study_hash": H1, "text": 7}) + "\n", "text"),
        (json.dumps({"study_hash": H1, "text": SENTINEL}) + "\n\n", "line 2"),
        (
            json.dumps({"study_hash": H1, "text": SENTINEL})
            + "\n"
            + json.dumps({"study_hash": H1, "text": SENTINEL})
            + "\n",
            "line 2",
        ),
        ("", "no studies"),
    ],
)
def test_a_malformed_input_is_named_by_line_without_its_text(
    setup: Setup, capsys: pytest.CaptureFixture[str], content: str, message: str
) -> None:
    setup.generated.write_text(content, encoding="utf-8")

    assert setup.main(setup.args(setup.tmp / "out")) == 1
    err = capsys.readouterr().err
    assert "generated" in err and message in err
    assert SENTINEL not in err and str(setup.tmp) not in err


def test_a_byte_order_mark_is_not_part_of_the_input(setup: Setup) -> None:
    setup.generated.write_bytes(b"\xef\xbb\xbf" + setup.generated.read_bytes())

    assert setup.main(setup.args(setup.tmp / "out")) == 0


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_lines_end_at_a_newline_only(setup: Setup, newline: bytes) -> None:
    """A line separator inside a text (U+2028, valid unescaped in JSON) is part of the text."""
    texts = {H1: f"{SENTINEL} one\u2028two", H2: GENERATED[H2]}
    lines = [json.dumps({"study_hash": h, "text": t}, ensure_ascii=False) for h, t in texts.items()]
    setup.generated.write_bytes(newline.join(line.encode("utf-8") for line in lines) + newline)

    assert setup.main(setup.args(setup.tmp / "out")) == 0


def test_the_input_hashes_are_of_the_bytes_read(setup: Setup) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    inputs = _summary(out)["inputs"]

    assert inputs["reference"] == {
        "sha256": hashlib.sha256(setup.reference.read_bytes()).hexdigest(),
        "studies": 2,
    }


def test_a_missing_vocabulary_is_named_by_its_option(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup.args(setup.tmp / "out")
    args[args.index("--vocab") + 1] = str(setup.tmp / "missing.yaml")

    assert setup.main(args) == 1
    err = capsys.readouterr().err
    assert "--vocab" in err and str(setup.tmp) not in err


def test_inputs_must_hold_the_same_studies(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_jsonl(setup.reference, {H1: REFERENCE[H1], f"{3:064x}": "x", f"{4:064x}": "y"})

    assert setup.main(setup.args(setup.tmp / "out")) == 1
    err = capsys.readouterr().err
    assert "1 generated" in err and "2 reference" in err
    assert H2 not in err


def test_a_missing_input_is_named_by_its_option(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.reference.unlink()

    assert setup.main(setup.args(setup.tmp / "out")) == 1
    err = capsys.readouterr().err
    assert "reference" in err and "not found" in err
    assert str(setup.tmp) not in err
