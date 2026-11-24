"""The OTHER placeholder words and their loader (task 3d round 2; decision 0010 amendment
2026-11-24), and the rule on the real vocabulary: an OTHER text that is only words of its
region's scope names no finding."""

import json
from pathlib import Path

import pytest

from chestxpg.enums import Outcome
from chestxpg.executor.runners import (
    DEFAULT_OTHER_TEXT,
    OtherTextError,
    load_other_placeholders,
    replay_region_reply,
)
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH


def _file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "other_text.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_loader_gives_the_words_lower_cased(tmp_path: Path) -> None:
    path = _file(tmp_path, 'placeholder_texts: ["None", "n/a"]\n')

    assert load_other_placeholders(path) == frozenset({"none", "n/a"})


@pytest.mark.parametrize(
    "text",
    [
        "placeholder_texts: []\n",
        "placeholder_texts: [1]\n",
        'placeholder_texts: ["  "]\n',
        'placeholder_texts: ["none"]\nother: 1\n',
        "- none\n",
        "placeholder_texts: [\n",
    ],
)
def test_a_malformed_file_is_refused(tmp_path: Path, text: str) -> None:
    with pytest.raises(OtherTextError):
        load_other_placeholders(_file(tmp_path, text))


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(OtherTextError, match="cannot read"):
        load_other_placeholders(tmp_path / "missing.yaml")


@pytest.mark.integrity
def test_the_committed_list_loads_and_holds_none() -> None:
    assert "none" in load_other_placeholders(REPO_ROOT / DEFAULT_OTHER_TEXT)


def _airway_reply(text: str, region: str = "airway_mediastinum") -> dict[str, object]:
    item = {
        "region": region,
        "concept": "OTHER",
        "other_text": text,
        "assertion": "present_definite",
    }
    return {"description": "d", "findings": [item], "yes_no": []}


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("trachea", False),
        ("Hila.", False),
        ("mediastinal contours", False),
        ("tracheal deviation", True),
        ("widened mediastinum", True),
    ],
)
def test_on_the_real_vocabulary_a_scope_word_alone_names_no_finding(text: str, kept: bool) -> None:
    vocabulary = load_vocabulary(SPEC_VOCAB_PATH)
    parsed = _airway_reply(text)
    replay = replay_region_reply(
        vocabulary, "assess_region:airway_mediastinum", json.dumps(parsed), parsed, Outcome.OK
    )

    assert replay is not None
    assert [a.other_text for a in replay.answers] == ([text] if kept else [])
    assert [i.kind.value for i in replay.issues] == ([] if kept else ["other_not_finding"])


def test_replay_applies_the_placeholder_words_it_is_given() -> None:
    vocabulary = load_vocabulary(SPEC_VOCAB_PATH)
    parsed = _airway_reply("none")
    args = (vocabulary, "assess_region:airway_mediastinum", json.dumps(parsed), parsed, Outcome.OK)

    kept = replay_region_reply(*args)
    dropped = replay_region_reply(*args, other_placeholders=frozenset({"none"}))

    assert kept is not None and [a.other_text for a in kept.answers] == ["none"]
    assert dropped is not None and dropped.answers == []


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("region", "text", "kept"),
    [
        ("heart", "cardiomegaly", True),  # shares five letters with "cardiac": a finding
        ("heart", "heart", False),
        ("pleura", "diaphragm", False),
        ("pleura", "diaphragmatic elevation", True),
        ("devices", "linear", True),
        ("bones_soft_tissue", "ribs", False),
    ],
)
def test_a_finding_word_that_resembles_a_scope_word_is_kept(
    region: str, text: str, kept: bool
) -> None:
    vocabulary = load_vocabulary(SPEC_VOCAB_PATH)
    parsed = _airway_reply(text, region)
    replay = replay_region_reply(
        vocabulary, f"assess_region:{region}", json.dumps(parsed), parsed, Outcome.OK
    )

    assert replay is not None
    assert [a.other_text for a in replay.answers] == ([text] if kept else [])
