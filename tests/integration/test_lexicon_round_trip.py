"""scripts/lexicon_round_trip.py (spec v0.8 §4.5 "Round-trip test (M2b)", D14; V7-11): every
phrase of both lexicons, rendered by the writer for every active concept, read by CheXbert and
compared with the vocabulary's expected values. Our own phrases only; stub CheXbert here."""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.enums import Assertion, Side, Zone
from chestxpg.evaluation import LabelTables, LabelValue, checkpoint_sha256
from chestxpg.evaluation.stubs import StubCheXbertModel
from chestxpg.executor.runners import render_finding, render_negative
from chestxpg.vocab import load_lexicon, load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH

pytestmark = pytest.mark.integrity

VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
SECOND = load_lexicon(REPO_ROOT / "config" / "lexicon_second.yaml")


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "lexicon_round_trip", REPO_ROOT / "scripts" / "lexicon_round_trip.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


S = _script()
FIRST_SIDED = S.sided_phrase(SPEC_VOCAB_PATH)
SECOND_SIDED = S.sided_phrase(REPO_ROOT / "config" / "lexicon_second.yaml")
LABELLED = [c for c in VOCAB.active_concept_ids() if VOCAB.concept(c).chexpert_label]


def test_expected_values_follow_the_vocabulary() -> None:
    assert S.expected_values(SPEC_VOCAB_PATH) == {
        "present_definite": ["positive"],
        "present_probable": ["positive", "uncertain"],
        "indeterminate": ["uncertain"],
        "absent": ["negative"],
        "absent_sided": ["negative"],
    }


def test_the_sided_phrases_come_from_the_files() -> None:
    assert FIRST_SIDED == "No {side_adj} {display}."
    assert SECOND_SIDED == "No evidence of {side_adj} {display}."


def test_every_labelled_active_concept_gets_every_phrase() -> None:
    cases = S.cases(VOCAB, "first", FIRST_SIDED)
    for concept in LABELLED:
        phrases = {c.phrase for c in cases if c.concept == concept}
        assert {a.value for a in Assertion} <= phrases, concept
        assert all(
            c.label == VOCAB.concept(concept).chexpert_label for c in cases if c.concept == concept
        )


def test_sentences_are_the_writers_own() -> None:
    cases = S.cases(VOCAB, "first", FIRST_SIDED)
    for case in cases:
        if case.phrase == "absent":
            assert case.sentence == render_negative(VOCAB, case.concept)
        elif case.phrase != "absent_sided":
            assert case.sentence == render_finding(
                VOCAB, case.concept, Assertion(case.phrase), Side(case.side), Zone(case.zone)
            )


def test_sided_and_zoned_variants_and_the_sided_negative() -> None:
    cases = S.cases(VOCAB, "first", FIRST_SIDED)
    effusion = [c for c in cases if c.concept == "PLEURAL_EFFUSION"]
    assert {c.side for c in effusion if c.phrase == "present_definite"} >= {"n/a", "right"}
    sided = [c for c in effusion if c.phrase == "absent_sided"]
    assert [c.sentence for c in sided] == ["No right pleural effusion."]


def test_the_second_lexicon_renders_other_sentences() -> None:
    first = {
        (c.concept, c.phrase, c.side, c.zone): c.sentence
        for c in S.cases(VOCAB, "first", FIRST_SIDED)
    }
    second = S.cases(VOCAB.with_lexicon(SECOND), "second", SECOND_SIDED)
    assert {c.lexicon for c in second} == {"second"}
    for case in second:
        key = (case.concept, case.phrase, case.side, case.zone)
        assert case.sentence != first[key], key
    negatives = {c.sentence for c in second if c.phrase == "absent"}
    assert "No evidence of pleural effusion." in negatives


def test_judge_compares_the_concepts_label_and_lists_the_others() -> None:
    case = S.Case("first", "EDEMA", "absent", "n/a", "n/a", "No edema.", "Edema")
    labels = {
        "Edema": LabelValue.POSITIVE,
        "No Finding": LabelValue.BLANK,
        "Cardiomegaly": LabelValue.NEGATIVE,
    }
    (result,) = S.judge([case], [labels], {"absent": ["negative"]})
    assert result.value == "positive" and result.matches is False
    assert result.others == {"Cardiomegaly": "negative"}


# ---- main, with a stub CheXbert -------------------------------------------------------------


class Setup:
    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.chexbert = tmp / "chexbert.pth"
        self.chexbert.write_bytes(b"synthetic chexbert")
        self.bert = tmp / "bert"
        self.bert.mkdir()
        (self.bert / "vocab.txt").write_bytes(b"synthetic vocabulary")
        tables = LabelTables.from_vocabulary(VOCAB)
        # every sentence reads positive on its own label: the negatives and the uncertain
        # phrases then mismatch
        sentences = [c for name, v, s in (("first", VOCAB, FIRST_SIDED),
                                         ("second", VOCAB.with_lexicon(SECOND), SECOND_SIDED))
                     for c in S.cases(v, name, s)]  # fmt: skip
        table = {}
        for case in sentences:
            row = dict.fromkeys(tables.all_labels, "blank")
            row[case.label] = "positive"
            table[case.sentence] = row
        self.sentences = sentences
        model = StubCheXbertModel(table, tables.all_labels)
        monkeypatch.setattr(S, "CHEXBERT_LOADER", lambda *_a, **_k: model)

    def args(self, *extra: str) -> list[str]:
        return [
            "--chexbert-checkpoint", str(self.chexbert),
            "--chexbert-revision", "r1",
            "--chexbert-sha256", checkpoint_sha256(self.chexbert),
            "--chexbert-bert-dir", str(self.bert),
            "--chexbert-bert-revision", "r2",
            "--chexbert-bert-sha256", checkpoint_sha256(self.bert),
            *extra,
        ]  # fmt: skip


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Setup:
    return Setup(tmp_path, monkeypatch)


def test_main_reports_matches_per_lexicon_and_phrase(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert S.main(setup.args("--json")) == 0
    summary = json.loads(capsys.readouterr().out)
    assert len(summary["results"]) == len(setup.sentences)
    assert summary["radgraph"].startswith("not run")
    for lexicon in ("first", "second"):
        phrases = summary["by_phrase"][lexicon]
        for phrase in ("present_definite", "present_probable"):
            assert phrases[phrase]["matching"] == phrases[phrase]["sentences"] > 0
        for phrase in ("indeterminate", "absent", "absent_sided"):
            assert phrases[phrase]["matching"] == 0 < phrases[phrase]["sentences"]


def test_main_prints_the_mismatches(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    assert S.main(setup.args()) == 0
    out = capsys.readouterr().out
    assert "mismatches:" in out
    assert "'No pulmonary edema.'" in out
    assert "'No evidence of pulmonary edema.'" in out


def test_main_refuses_a_checkpoint_that_does_not_match_its_pin(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    args = setup.args()
    args[args.index("--chexbert-sha256") + 1] = "0" * 64
    assert S.main(args) == 1
    assert "SHA-256 does not match" in capsys.readouterr().err


# ---- RadGraph (decision 0015, amendment 2026-11-24) -----------------------------------------


def test_radgraph_expected_values_follow_the_vocabulary() -> None:
    assert S.radgraph_expected(SPEC_VOCAB_PATH) == {
        "present_definite": ["OBS-DP"],
        "present_probable": ["OBS-DP", "OBS-U"],
        "indeterminate": ["OBS-U"],
        "absent": ["OBS-DA"],
        "absent_sided": ["OBS-DA"],
    }


def _annotation(entities: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "text": "",
        "entities": {
            str(n): {"tokens": tokens, "label": label, "start_ix": n, "end_ix": n, "relations": []}
            for n, (tokens, label) in enumerate(entities, start=1)
        },
    }


def test_judge_graphs_reads_the_observations_on_the_display_words() -> None:
    cases = [
        S.Case("first", "PLEURAL_EFFUSION", "absent", "n/a", "n/a", "No pleural effusion.", "x"),
        S.Case("first", "PLEURAL_EFFUSION", "absent", "n/a", "n/a", "No pleural effusion!", "x"),
        S.Case("first", "PLEURAL_EFFUSION", "absent", "n/a", "n/a", "No pleural effusion?", "x"),
    ]
    annotations = [
        _annotation([("pleural", "ANAT-DP"), ("effusion", "OBS-DA")]),  # matches
        _annotation([("effusion", "OBS-DP"), ("lungs", "OBS-DA")]),  # wrong; lungs not counted
        _annotation([("pleural", "ANAT-DP")]),  # no observation
    ]
    results = S.judge_graphs(VOCAB, cases, annotations, {"absent": ["OBS-DA"]})
    assert [(r.labels, r.matches) for r in results] == [
        (["OBS-DA"], True),
        (["OBS-DP"], False),
        ([], False),
    ]


class GraphSetup(Setup):
    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__(tmp, monkeypatch)
        from chestxpg.evaluation.stubs import StubRadGraphModel

        self.archive = tmp / "model.tar.gz"
        self.archive.write_bytes(b"synthetic radgraph")
        self.pubmedbert = tmp / "pubmedbert"
        self.pubmedbert.mkdir()
        (self.pubmedbert / "vocab.txt").write_bytes(b"synthetic")
        label = {
            "present_definite": "OBS-DP",
            "present_probable": "OBS-U",
            "indeterminate": "OBS-DP",  # wrong on purpose
            "absent": "OBS-DA",
            "absent_sided": "OBS-DA",
        }
        table = {}
        for case in self.sentences:
            word = (VOCAB.concept(case.concept).display or "").split()[-1]
            table[case.sentence] = _annotation([(word, label[case.phrase])])
        model = StubRadGraphModel(table)
        self.loads: list[dict[str, Any]] = []

        def load(path: Path, **options: Any) -> Any:
            self.loads.append(options)
            return model

        monkeypatch.setattr(S, "RADGRAPH_LOADER", load)

    def graph_args(self, *extra: str) -> list[str]:
        return self.args(
            "--radgraph-checkpoint", str(self.archive),
            "--radgraph-revision", "1.0.0",
            "--radgraph-sha256", checkpoint_sha256(self.archive),
            "--radgraph-bert-dir", str(self.pubmedbert),
            "--radgraph-bert-revision", "r3",
            "--radgraph-bert-sha256", checkpoint_sha256(self.pubmedbert),
            *extra,
        )  # fmt: skip


@pytest.fixture
def graph_setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GraphSetup:
    return GraphSetup(tmp_path, monkeypatch)


def test_main_runs_radgraph_when_its_files_are_given(
    graph_setup: GraphSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert S.main(graph_setup.graph_args("--json")) == 0
    summary = json.loads(capsys.readouterr().out)
    graph = summary["radgraph"]
    assert graph_setup.loads == [{"bert_dir": graph_setup.pubmedbert}]
    assert len(graph["results"]) == len(graph_setup.sentences)
    assert [p["source"]["name"] for p in graph["pins"]] == ["radgraph", "radgraph-bert"]
    for lexicon in ("first", "second"):
        phrases = graph["by_phrase"][lexicon]
        for phrase in ("present_definite", "present_probable", "absent", "absent_sided"):
            assert phrases[phrase]["matching"] == phrases[phrase]["sentences"] > 0
        assert phrases["indeterminate"]["matching"] == 0


def test_main_prints_the_radgraph_mismatches(
    graph_setup: GraphSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert S.main(graph_setup.graph_args()) == 0
    out = capsys.readouterr().out
    assert "RadGraph mismatches:" in out
    assert "'Possible pulmonary edema.'" in out


def test_main_refuses_some_radgraph_files_without_the_others(
    graph_setup: GraphSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    args = graph_setup.args("--radgraph-checkpoint", str(graph_setup.archive))
    assert S.main(args) == 2
    assert "RadGraph needs --radgraph-revision" in capsys.readouterr().err
    assert graph_setup.loads == []


def test_without_radgraph_files_radgraph_is_not_run(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert S.main(setup.args("--json")) == 0
    assert json.loads(capsys.readouterr().out)["radgraph"].startswith("not run")
