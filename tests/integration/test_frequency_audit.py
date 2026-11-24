"""scripts/frequency_audit.py (spec v0.8 §8 "Vocabulary frequency audit (D9)"; researcher
decision 2026-11-24): candidate-concept mentions in PILOT + POOL Findings, and active-concept
CheXpert counts on the same studies. Counts and fixed names only; never CONFIRM or TEST."""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from chestxpg.data import layout, pipeline
from chestxpg.data.references import read_manifest
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.mimic import install_fixture

pytestmark = pytest.mark.integrity

KEY = "synthetic-audit-key"
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
REPORT = """                                 FINAL REPORT
 EXAMINATION:  CHEST (PA AND LAT)

 INDICATION:  Cough.

 FINDINGS:

 {findings}

 IMPRESSION:

 As above.
"""


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "frequency_audit", REPO_ROOT / "scripts" / "frequency_audit.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


S = _script()
TERMS = S.load_terms(S.DEFAULT_TERMS, VOCAB)


# ---- the term file and the matcher ---------------------------------------------------------


def test_the_committed_terms_cover_exactly_the_candidate_concepts() -> None:
    candidates = {c for c in VOCAB.concept_ids() if VOCAB.concept(c).status.value == "candidate"}
    assert set(TERMS) == candidates
    # each list holds its candidate's display name, or (scarring) a word of it
    for concept, terms in TERMS.items():
        assert VOCAB.concept(concept).display.lower().split(" or ")[0] in " ".join(terms), concept


def _terms_file(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "terms.yaml"
    path.write_text(body, encoding="utf-8")
    return path


def test_a_terms_file_must_list_exactly_the_candidates(tmp_path: Path) -> None:
    with pytest.raises(S.TermsError, match="exactly the candidate concepts"):
        S.load_terms(_terms_file(tmp_path, "terms:\n  EMPHYSEMA: [emphysema]\n"), VOCAB)
    with pytest.raises(S.TermsError, match="exactly the key"):
        S.load_terms(_terms_file(tmp_path, "words: {}\n"), VOCAB)


def test_terms_must_be_non_empty_lower_case_lists(tmp_path: Path) -> None:
    body = "terms:\n" + "".join(f"  {c}: [x]\n" for c in TERMS)
    S.load_terms(_terms_file(tmp_path, body), VOCAB)
    with pytest.raises(S.TermsError, match="lower case"):
        S.load_terms(_terms_file(tmp_path, body.replace("[x]", "[X]", 1)), VOCAB)
    with pytest.raises(S.TermsError, match="non-empty list"):
        S.load_terms(_terms_file(tmp_path, body.replace("[x]", "[]", 1)), VOCAB)


MATCHER = S.Matcher(TERMS, VOCAB.negation_cues())


def test_a_term_as_whole_words_is_a_mention() -> None:
    assert MATCHER.mentions("There is emphysema.") == {"EMPHYSEMA": True}
    assert MATCHER.mentions("Hyperinflated lungs.") == {"HYPERINFLATION": True}
    # line breaks inside a term still match; a longer word does not
    assert MATCHER.mentions("Low lung\n volumes.") == {"LOW_LUNG_VOLUMES": True}
    assert MATCHER.mentions("Scarabs.") == {}


def test_a_negation_cue_earlier_in_the_sentence_negates_the_mention() -> None:
    assert MATCHER.mentions("No emphysema.") == {"EMPHYSEMA": False}
    assert MATCHER.mentions("Emphysema is not new.") == {"EMPHYSEMA": True}  # cue after
    # a cue in an earlier sentence does not reach it
    assert MATCHER.mentions("No effusion. Emphysema.") == {"EMPHYSEMA": True}
    # one plain mention is enough
    assert MATCHER.mentions("No emphysema on the left. Emphysema on the right.") == {
        "EMPHYSEMA": True
    }


def test_several_candidates_in_one_text() -> None:
    text = "Median sternotomy wires. Degenerative changes of the spine. No osteopenia."
    assert MATCHER.mentions(text) == {
        "SURGICAL_CLIPS_WIRES": True,
        "DEGENERATIVE_SPINE_CHANGES": True,
        "OSTEOPENIA": False,
    }


# ---- the script on the synthetic MIMIC fixture ---------------------------------------------


class Setup:
    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        dirs = install_fixture(tmp / "data")
        self.jpg, self.reports = dirs.jpg, dirs.reports
        self.manifests = tmp / "manifests"
        pipeline.prepare(
            dirs.jpg,
            dirs.reports,
            self.manifests,
            VOCAB,
            seed=3,
            hash_key=KEY.encode(),
            pilot_size=2,
            confirm_size=2,
        )
        self.split = {
            name: read_manifest(self.manifests / f"manifest_{name}.csv")
            for name in ("pilot", "pool", "confirm", "test")
        }
        monkeypatch.setenv("CHESTXPG_HASH_KEY", KEY)

    def write(self, split: str, n: int, findings: str) -> None:
        row = self.split[split][n]
        path = self.reports / layout.report_path(row.subject_id, row.study_id)
        path.write_text(REPORT.format(findings=findings), encoding="utf-8")

    def args(self, *extra: str) -> list[str]:
        return [
            "--manifest-dir",
            str(self.manifests),
            "--jpg-dir",
            str(self.jpg),
            "--reports-dir",
            str(self.reports),
            *extra,
        ]


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Setup:
    return Setup(tmp_path, monkeypatch)


def _summary(setup: Setup, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    assert S.main(setup.args("--json")) == 0
    return json.loads(capsys.readouterr().out)


def test_counts_pilot_and_pool_mentions_and_never_confirm_or_test(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert setup.split["pool"], "the fixture has POOL studies"
    setup.write("pilot", 0, "The lungs are hyperinflated, with emphysema. No effusion.")
    setup.write("pool", 0, "There is no emphysema. Median sternotomy wires are intact.")
    for split in ("confirm", "test"):
        for n in range(len(setup.split[split])):
            setup.write(split, n, "Severe emphysema. Osteopenia. Low lung volumes.")
    summary = _summary(setup, capsys)
    c = summary["candidates"]
    assert c["EMPHYSEMA"]["mentioned"] == 1
    assert c["EMPHYSEMA"]["negated_only"] == 1
    assert c["HYPERINFLATION"]["mentioned"] == 1
    assert c["SURGICAL_CLIPS_WIRES"]["mentioned"] == 1
    assert c["OSTEOPENIA"]["mentioned"] == 0
    assert c["LOW_LUNG_VOLUMES"]["mentioned"] == 0
    assert set(summary["splits"]) == {"PILOT", "POOL"}
    assert summary["splits"]["PILOT"]["studies"] == len(setup.split["pilot"])
    assert summary["splits"]["POOL"]["studies"] == len(setup.split["pool"])


def test_marks_a_candidate_mentioned_in_a_tenth_of_the_studies(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.write("pilot", 0, "There is emphysema.")
    setup.write("pilot", 1, "There is emphysema.")
    summary = _summary(setup, capsys)
    read = summary["studies_read"]
    assert summary["candidates"]["EMPHYSEMA"]["mentioned"] == 2
    assert 0.1 * read <= 2
    assert summary["candidates"]["EMPHYSEMA"]["for_researchers"] is True
    assert summary["candidates"]["OSTEOPENIA"]["for_researchers"] is False


def test_counts_active_concepts_from_the_chexpert_labels(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = _summary(setup, capsys)
    labelled = {c for c in VOCAB.active_concept_ids() if VOCAB.concept(c).chexpert_label}
    assert set(summary["active"]) == labelled
    assert all(0 <= n <= summary["studies_read"] for n in summary["active"].values())


def test_prints_no_study_id_hash_text_or_path(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.write("pilot", 0, "Zzsecret emphysema finding.")
    assert S.main(setup.args()) == 0
    out = capsys.readouterr().out
    assert "zzsecret" not in out.lower()
    for rows in setup.split.values():
        for row in rows:
            for value in (row.study_id, row.study_hash, row.subject_id):
                assert value not in out
    assert str(setup.reports) not in out


def test_refuses_a_manifest_whose_hashes_do_not_match_the_key(
    setup: Setup, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CHESTXPG_HASH_KEY", "another-key")
    assert S.main(setup.args()) == 2
    assert "does not match the key" in capsys.readouterr().err
