"""The CheXbert adapter's torch-free parts (decision 0015), as CheXbert's own code does them
(stanfordmlgroup/CheXbert): the output heads and class encoding from a config file (labels
are never written in code, hard rule 1), report normalisation, and the 512-token rule."""

import hashlib
from pathlib import Path
from typing import Any

import pytest
import yaml

from chestxpg.evaluation import CheXbertHeads, EvaluationError, LabelTables, LabelValue
from chestxpg.evaluation.chexbert import normalise_report, truncate_ids

CLASSES = ["blank", "positive", "negative", "uncertain"]


def heads_file(path: Path, **changes: Any) -> Path:
    heads = [{"label": f"Label {x}", "classes": 4} for x in "ABCDEF"]
    heads.append({"label": "Label G", "classes": 2})
    config: dict[str, Any] = {
        "source": "fixture",
        "classes": CLASSES,
        "heads": heads,
        "max_tokens": 512,
        "batch_size": 18,
    }
    config.update(changes)
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


def test_the_heads_are_read_in_model_order(tmp_path: Path, tables: LabelTables) -> None:
    heads = CheXbertHeads.from_file(heads_file(tmp_path / "h.yaml"), tables)

    assert [h.label for h in heads.heads] == [f"Label {x}" for x in "ABCDEFG"]
    assert heads.classes == tuple(LabelValue(c) for c in CLASSES)
    assert (heads.max_tokens, heads.batch_size) == (512, 18)


def test_the_file_is_pinned_by_its_hash(tmp_path: Path, tables: LabelTables) -> None:
    path = heads_file(tmp_path / "h.yaml")

    assert (
        CheXbertHeads.from_file(path, tables).sha256
        == hashlib.sha256(path.read_bytes()).hexdigest()
    )


def test_class_indices_decode_head_by_head(tmp_path: Path, tables: LabelTables) -> None:
    heads = CheXbertHeads.from_file(heads_file(tmp_path / "h.yaml"), tables)

    decoded = heads.decode([0, 1, 2, 3, 0, 1, 1])

    assert decoded == {
        "Label A": LabelValue.BLANK,
        "Label B": LabelValue.POSITIVE,
        "Label C": LabelValue.NEGATIVE,
        "Label D": LabelValue.UNCERTAIN,
        "Label E": LabelValue.BLANK,
        "Label F": LabelValue.POSITIVE,
        "Label G": LabelValue.POSITIVE,  # a two-class head: blank or positive
    }
    assert set(decoded) == set(tables.all_labels)


@pytest.mark.parametrize(("indices", "message"), [([0] * 6, "7 heads"), ([0] * 6 + [2], "Label G")])
def test_indices_that_do_not_fit_the_heads_are_refused(
    tmp_path: Path, tables: LabelTables, indices: list[int], message: str
) -> None:
    heads = CheXbertHeads.from_file(heads_file(tmp_path / "h.yaml"), tables)

    with pytest.raises(EvaluationError, match=message):
        heads.decode(indices)


def _heads(*letters_and_classes: tuple[str, int]) -> list[dict[str, Any]]:
    return [{"label": f"Label {x}", "classes": n} for x, n in letters_and_classes]


ALL = [(x, 4) for x in "ABCDEF"] + [("G", 2)]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"heads": _heads(*ALL[:-1])}, "Label G"),  # a label without a head
        ({"heads": _heads(*ALL, ("Z", 4))}, "Label Z"),  # a head the vocabulary lacks
        ({"heads": _heads(*ALL, ("A", 4))}, "Label A"),  # two heads for one label
        ({"heads": _heads(*ALL[:-1], ("G", 5))}, "Label G"),  # more classes than values
        ({"classes": ["blank", "positive", "negative", "maybe"]}, "maybe"),
        ({"classes": ["blank", "positive", "positive", "uncertain"]}, "once"),
        ({"max_tokens": 1}, "max_tokens"),
        ({"batch_size": 0}, "batch_size"),
    ],
)
def test_an_unusable_heads_file_is_refused(
    tmp_path: Path, tables: LabelTables, changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(EvaluationError, match=message):
        CheXbertHeads.from_file(heads_file(tmp_path / "h.yaml", **changes), tables)


def test_a_missing_heads_file_is_an_error_without_its_path(
    tmp_path: Path, tables: LabelTables
) -> None:
    with pytest.raises(EvaluationError, match="cannot be read") as caught:
        CheXbertHeads.from_file(tmp_path / "missing.yaml", tables)

    assert str(tmp_path) not in str(caught.value)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("  There is\na  spot.\t\t", "There is a spot."),
        ("one\r\ntwo", "one two"),
        ("", ""),
        ("   ", ""),
    ],
)
def test_reports_are_normalised_as_chexbert_does(text: str, expected: str) -> None:
    """CheXbert strips, replaces newlines, collapses whitespace and strips again."""
    assert normalise_report(text) == expected


def test_token_ids_are_cut_at_the_limit_keeping_the_separator() -> None:
    """CheXbert: over 512 ids, the first 511 then [SEP]."""
    ids = list(range(600))

    assert truncate_ids(ids, 512, sep_id=-1) == [*range(511), -1]
    assert truncate_ids(ids[:512], 512, sep_id=-1) == ids[:512]
