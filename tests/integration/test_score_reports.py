"""scripts/score_reports.py on synthetic report files (decision 0015): one generated file per arm
and one reference file, each with its header; every checkpoint is checked against its pin
before a model loads; per-study scores and summary counts go outside the repository; the
script prints counts only. The model loaders are replaced by stub models."""

import hashlib
import importlib.util
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.data.report_files import (
    MACHINE_GENERATED_NOTICE,
    REFERENCE_LABEL,
    ReportFileHeader,
    ReportKind,
    write_report_file,
)
from chestxpg.evaluation import (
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
ARMS = {
    "D": {H1: f"{SENTINEL} d one", H2: f"{SENTINEL} d two"},
    "F1": {H1: f"{SENTINEL} f one", H2: f"{SENTINEL} f two"},
}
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
    ARMS["D"][H1]: _labels(A="positive"),  # = reference: no error
    ARMS["D"][H2]: _labels(B="uncertain"),  # false B, missed C
    ARMS["F1"][H1]: _labels(C="positive"),  # false C, missed A
    ARMS["F1"][H2]: _labels(C="positive"),  # = reference: no error
    REFERENCE[H1]: _labels(A="positive"),
    REFERENCE[H2]: _labels(C="positive"),
}
GREEN_TABLE = {
    (REFERENCE[H2], ARMS["D"][H2]): GREEN_OUTPUT,  # (e) is left out: 2 significant errors
    (REFERENCE[H1], ARMS["F1"][H1]): "No sections at all.",  # unparsed
}


def _stub_loaders(calls: list[tuple[str, dict[str, Any]]]) -> dict[str, Callable[..., Any]]:
    models = {
        "chexbert": StubCheXbertModel(CHEXBERT_TABLE, TABLES.all_labels),
        "radgraph": StubRadGraphModel({}),
        "green": StubGreenModel(GREEN_TABLE),
    }

    def loader(name: str) -> Callable[..., Any]:
        def load(path: Path, **options: Any) -> Any:
            calls.append((name, options))
            return models[name]

        return load

    return {name: loader(name) for name in models}


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "score_reports", REPO_ROOT / "scripts" / "score_reports.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def generated_header(label: str, studies: int = 2, **changes: Any) -> ReportFileHeader:
    fields: dict[str, Any] = {
        "kind": ReportKind.GENERATED,
        "label": label,
        "machine_generated": True,
        "notice": MACHINE_GENERATED_NOTICE,
        "simulated": False,
        "studies": studies,
        "source": {"run_id": f"run-{label}"},
    }
    return ReportFileHeader(**(fields | changes))


def reference_header(studies: int = 2) -> ReportFileHeader:
    return ReportFileHeader(
        kind=ReportKind.REFERENCE,
        label=REFERENCE_LABEL,
        machine_generated=False,
        studies=studies,
        source={"manifest": "manifest_test.csv"},
    )


def _heads_config(path: Path) -> Path:
    """A heads file for the fixture vocabulary's labels (the real one names the 14 labels)."""
    heads = [{"label": f"Label {x}", "classes": 4} for x in "ABCDEF"]
    heads.append({"label": "Label G", "classes": 2})
    config = {
        "source": "fixture",
        "classes": ["blank", "positive", "negative", "uncertain"],
        "heads": heads,
        "max_tokens": 512,
        "batch_size": 18,
    }
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


class Setup:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.repo = tmp_path / "repo"
        self.repo.mkdir()
        inputs = tmp_path / "inputs"
        inputs.mkdir()
        self.generated = {
            label: inputs / f"generated_{label}.jsonl" for label in ARMS
        }  # fmt: skip
        for label, path in self.generated.items():
            write_report_file(path, generated_header(label), ARMS[label])
        self.reference = inputs / "reference.jsonl"
        write_report_file(self.reference, reference_header(), REFERENCE)
        models = tmp_path / "models"
        (models / "bert").mkdir(parents=True)
        (models / "green").mkdir()
        (models / "radgraph").mkdir()
        (models / "pubmedbert").mkdir()
        self.chexbert = models / "chexbert.pth"
        self.chexbert.write_bytes(b"synthetic chexbert")
        self.bert = models / "bert"
        (self.bert / "vocab.txt").write_bytes(b"synthetic vocabulary")
        self.radgraph = models / "radgraph"
        (self.radgraph / "weights.th").write_bytes(b"synthetic radgraph")
        self.pubmedbert = models / "pubmedbert"
        (self.pubmedbert / "vocab.txt").write_bytes(b"synthetic pubmedbert vocabulary")
        self.green = models / "green"
        (self.green / "model.safetensors").write_bytes(b"synthetic green")
        self.heads = _heads_config(models / "chexbert_heads.yaml")
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def args(self, out: Path, *extra: str, evaluators: str | None = None) -> list[str]:
        args = [
            *(a for path in self.generated.values() for a in ("--generated", str(path))),
            "--reference", str(self.reference),
            "--out", str(out),
            "--vocab", str(VOCAB_PATH),
            "--chexbert-checkpoint", str(self.chexbert),
            "--chexbert-revision", "rev-c",
            "--chexbert-sha256", checkpoint_sha256(self.chexbert),
            "--chexbert-bert-dir", str(self.bert),
            "--chexbert-bert-revision", "rev-b",
            "--chexbert-bert-sha256", checkpoint_sha256(self.bert),
            "--chexbert-config", str(self.heads),
            "--radgraph-checkpoint", str(self.radgraph),
            "--radgraph-revision", "1.0.0",
            "--radgraph-sha256", checkpoint_sha256(self.radgraph),
            "--radgraph-bert-dir", str(self.pubmedbert),
            "--radgraph-bert-revision", "rev-p",
            "--radgraph-bert-sha256", checkpoint_sha256(self.pubmedbert),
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


def test_a_run_scores_every_arm_with_every_evaluator(setup: Setup) -> None:
    out = setup.tmp / "out"

    assert setup.main(setup.args(out)) == 0

    keys = [(s["study_hash"], s["arm"], s["evaluator"]) for s in _scores(out)]
    assert keys == [
        (h, arm, evaluator)
        for h in (H1, H2)
        for arm in ("D", "F1")
        for evaluator in ("chexbert", "radgraph", "green")
    ]


def test_per_study_scores_follow_each_arm_s_text(setup: Setup) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    by_key = {(s["study_hash"], s["arm"], s["evaluator"]): s["measures"] for s in _scores(out)}

    assert by_key[(H1, "D", "chexbert")]["primary.errors"] == 0
    assert by_key[(H2, "D", "chexbert")]["primary.errors"] == 2
    assert by_key[(H2, "D", "chexbert")]["primary.false_findings.Label B"] == 1
    assert by_key[(H1, "F1", "chexbert")]["primary.errors"] == 2
    assert by_key[(H2, "D", "green")]["significant_errors"] == 2  # (e) left out
    assert by_key[(H1, "F1", "green")]["significant_errors"] is None  # unparsed, never 0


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


def test_the_summary_counts_per_arm(setup: Setup) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    summary = _summary(out)

    assert summary["arms"] == ["D", "F1"]
    assert summary["studies"] == 2
    assert summary["counts"]["D"]["chexbert"]["primary.errors"] == 2
    assert summary["counts"]["F1"]["chexbert"]["primary.missed_findings.Label A"] == 1
    assert summary["counts"]["D"]["green"]["significant_errors"] == 2
    assert summary["counts"]["D"]["radgraph"] == {}  # F1 values are scores, not counts
    assert summary["not_scored"]["F1"]["green"]["significant_errors"] == 1


def test_the_summary_reports_green_s_unparsed_rate_and_complete_cases(setup: Setup) -> None:
    """Unparsed counts are missing, never zero; the primary analysis uses the studies GREEN
    parsed in every arm (decision 0015)."""
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    assert _summary(out)["green"] == {
        "unparsed": {"D": 0, "F1": 1},
        "unparsed_rate": {"D": 0.0, "F1": 0.5},
        "complete_case_studies": 1,
    }


def test_without_green_there_is_no_complete_case_count(setup: Setup) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out, evaluators="chexbert"))

    assert _summary(out)["green"] is None


def test_the_summary_holds_the_pins_headers_and_hashes(setup: Setup) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    summary = _summary(out)

    (chexbert,) = [e for e in summary["evaluators"] if e["name"] == "chexbert"]
    assert chexbert["checkpoint"]["revision"] == "rev-c"
    assert chexbert["checkpoint"]["source"]["repository"] == "StanfordAIMI/RRG_scorers"
    (bert,) = chexbert["auxiliary"]
    assert bert["source"]["repository"] == "google-bert/bert-base-uncased"
    assert bert["sha256"] == checkpoint_sha256(setup.bert)
    assert chexbert["config_sha256"] == hashlib.sha256(setup.heads.read_bytes()).hexdigest()
    (radgraph,) = [e for e in summary["evaluators"] if e["name"] == "radgraph"]
    assert radgraph["checkpoint"]["source"]["host"] == "physionet"
    assert radgraph["checkpoint"]["source"]["repository"] == "radgraph/1.0.0"
    generated = summary["inputs"]["generated"]["F1"]
    assert generated["sha256"] == hashlib.sha256(setup.generated["F1"].read_bytes()).hexdigest()
    assert generated["header"]["machine_generated"] is True
    assert summary["inputs"]["reference"]["header"]["kind"] == "reference"
    assert summary["vocabulary"]["sha256"] == hashlib.sha256(VOCAB_PATH.read_bytes()).hexdigest()
    assert (
        summary["outputs"]["scores.jsonl"]
        == hashlib.sha256((out / "scores.jsonl").read_bytes()).hexdigest()
    )


def test_the_chexbert_loader_gets_the_bert_directory_and_the_heads(setup: Setup) -> None:
    setup.main(setup.args(setup.tmp / "out"))

    (options,) = [o for name, o in setup.calls if name == "chexbert"]
    assert options["bert_dir"] == setup.bert
    assert [h.label for h in options["heads"].heads][-1] == "Label G"


def test_stub_models_mark_the_run_simulated(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    assert _summary(out)["simulated"] is True
    assert "SIMULATED" in capsys.readouterr().out


def test_a_generated_file_from_a_scripted_run_marks_the_run_simulated(setup: Setup) -> None:
    """Even with real models, scores of scripted outputs are not results."""
    setup.generated["D"].unlink()
    write_report_file(setup.generated["D"], generated_header("D", simulated=True), ARMS["D"])
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    assert _summary(out)["simulated"] is True


def test_the_script_prints_counts_only(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    out = setup.tmp / "out"
    setup.main(setup.args(out))

    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "studies scored: 2 per arm (D, F1)" in text
    assert "D chexbert primary: false findings 1, missed findings 1, errors 2" in text
    assert "green unparsed: D 0 of 2, F1 1 of 2; complete-case studies: 1 of 2" in text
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
        "--generated", str(setup.generated["D"]),
        "--reference", str(setup.reference),
        "--out", str(out),
        "--vocab", str(VOCAB_PATH),
        "--evaluators", "green",
        "--green-model", str(setup.green),
        "--green-revision", "rev-g",
        "--green-sha256", checkpoint_sha256(setup.green),
    ]  # fmt: skip

    assert setup.main(args) == 0
    assert {s["evaluator"] for s in _scores(out)} == {"green"}
    assert [name for name, _ in setup.calls] == ["green"]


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


@pytest.mark.parametrize(
    "missing", ["--chexbert-sha256", "--chexbert-bert-dir", "--radgraph-revision", "--green-model"]
)
def test_a_selected_evaluator_needs_all_its_arguments(
    setup: Setup, capsys: pytest.CaptureFixture[str], missing: str
) -> None:
    args = setup.args(setup.tmp / "out")
    at = args.index(missing)
    del args[at : at + 2]

    assert setup.main(args) == 2
    assert missing in capsys.readouterr().err
    assert setup.calls == []


def test_the_rrg_scorers_radgraph_source_is_gone(setup: Setup) -> None:
    with pytest.raises(SystemExit) as caught:
        setup.main(setup.args(setup.tmp / "out", "--radgraph-source", "rrg-scorers"))

    assert caught.value.code == 2


def test_an_unknown_evaluator_is_refused(setup: Setup) -> None:
    with pytest.raises(SystemExit) as caught:
        setup.main(setup.args(setup.tmp / "out", evaluators="chexbert,bleu"))

    assert caught.value.code == 2


@pytest.mark.parametrize("which", ["chexbert", "bert", "radgraph", "pubmedbert"])
def test_a_checkpoint_that_does_not_match_its_pin_is_never_loaded(
    setup: Setup, capsys: pytest.CaptureFixture[str], which: str
) -> None:
    out = setup.tmp / "out"
    args = setup.args(out)  # pins the files as they are now
    target = {
        "chexbert": setup.chexbert,
        "bert": setup.bert / "vocab.txt",
        "radgraph": setup.radgraph / "weights.th",
        "pubmedbert": setup.pubmedbert / "vocab.txt",
    }[which]
    target.write_bytes(b"changed after pinning")

    assert setup.main(args) == 1
    err = capsys.readouterr().err
    assert "SHA-256" in err
    assert setup.calls == []
    assert not out.exists()


def test_a_heads_file_that_does_not_name_the_vocabulary_s_labels_is_refused(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    config = yaml.safe_load(setup.heads.read_text(encoding="utf-8"))
    config["heads"][0]["label"] = "Label Z"
    setup.heads.write_text(yaml.safe_dump(config), encoding="utf-8")

    assert setup.main(setup.args(setup.tmp / "out")) == 1
    assert "Label Z" in capsys.readouterr().err
    assert setup.calls == []


def test_two_files_of_one_arm_are_refused(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    args = setup.args(setup.tmp / "out", "--generated", str(setup.generated["D"]))

    assert setup.main(args) == 1
    assert "D" in capsys.readouterr().err


def test_a_reference_file_is_not_accepted_as_generated_or_the_reverse(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    swapped = setup.args(setup.tmp / "one")
    at = swapped.index("--reference")
    swapped[at + 1] = str(setup.generated["D"])
    assert setup.main(swapped) == 1
    assert "reference" in capsys.readouterr().err

    as_generated = setup.args(setup.tmp / "two", "--generated", str(setup.reference))
    assert setup.main(as_generated) == 1
    assert "generated" in capsys.readouterr().err


def test_every_arm_must_hold_the_reference_s_studies(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.generated["F1"].unlink()
    write_report_file(
        setup.generated["F1"], generated_header("F1", studies=1), {H1: ARMS["F1"][H1]}
    )

    assert setup.main(setup.args(setup.tmp / "out")) == 1
    err = capsys.readouterr().err
    assert "F1" in err and "1 reference" in err
    assert H2 not in err


def test_a_malformed_input_is_named_by_line_without_its_text(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = setup.generated["D"].read_text(encoding="utf-8").split("\n")
    lines[2] = json.dumps({"study_hash": H2, "text": SENTINEL, "extra": 1})
    setup.generated["D"].write_bytes("\n".join(lines).encode("utf-8"))

    assert setup.main(setup.args(setup.tmp / "out")) == 1
    err = capsys.readouterr().err
    assert "generated" in err and "line 3" in err
    assert SENTINEL not in err and str(setup.tmp) not in err


def test_a_missing_vocabulary_is_named_by_its_option(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup.args(setup.tmp / "out")
    args[args.index("--vocab") + 1] = str(setup.tmp / "missing.yaml")

    assert setup.main(args) == 1
    err = capsys.readouterr().err
    assert "--vocab" in err and str(setup.tmp) not in err


def _extra_installed() -> bool:
    return any(importlib.util.find_spec(m) is not None for m in ("torch", "green_score"))


@pytest.mark.skipif(_extra_installed(), reason="the evaluators extra is installed")
def test_without_the_evaluators_extra_the_script_says_how_to_install_it(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    out = setup.tmp / "out"

    assert setup.main(setup.args(out, evaluators="chexbert,green"), stubs=False) == 2
    assert "--extra evaluators" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.skipif(
    importlib.util.find_spec("radgraph") is not None, reason="the evaluators extra is installed"
)
def test_without_the_extra_radgraph_says_how_to_install_it(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    out = setup.tmp / "out"

    assert setup.main(setup.args(out, evaluators="radgraph"), stubs=False) == 2
    assert "--extra evaluators" in capsys.readouterr().err
    assert not out.exists()


def test_radgraph_gets_its_transformer_and_records_its_pin(setup: Setup) -> None:
    out = setup.tmp / "out"
    assert setup.main(setup.args(out, evaluators="radgraph")) == 0
    assert setup.calls == [("radgraph", {"bert_dir": setup.pubmedbert})]
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    (radgraph,) = summary["evaluators"]
    (auxiliary,) = radgraph["auxiliary"]
    assert auxiliary["source"]["repository"] == (
        "microsoft/BiomedNLP-PubMedBERT-base-uncased-abstract-fulltext"
    )
    assert auxiliary["sha256"] == checkpoint_sha256(setup.pubmedbert)


def test_green_gets_its_authors_batch_size_of_8_by_default(setup: Setup) -> None:
    assert setup.main(setup.args(setup.tmp / "scores", evaluators="green")) == 0

    (options,) = [o for name, o in setup.calls if name == "green"]
    assert options == {"batch_size": 8}


def test_green_batch_size_is_passed_to_its_loader(setup: Setup) -> None:
    out = setup.tmp / "scores"

    assert setup.main(setup.args(out, "--green-batch-size", "4", evaluators="green")) == 0

    (options,) = [o for name, o in setup.calls if name == "green"]
    assert options == {"batch_size": 4}


@pytest.mark.parametrize("size", ["0", "-2", "four"])
def test_a_green_batch_size_that_is_not_a_positive_integer_is_refused(
    setup: Setup, size: str
) -> None:
    with pytest.raises(SystemExit) as caught:
        setup.main(setup.args(setup.tmp / "scores", "--green-batch-size", size))
    assert caught.value.code == 2
    assert setup.calls == []
