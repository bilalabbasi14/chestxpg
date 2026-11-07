"""Strata from CheXbert labels of the references (spec v0.7 §8.3, D11; decision 0014): abnormal
if any strata label is positive or uncertain on the reference, otherwise normal. A source with
the shape of the M0 `StrataSource`, so it can replace the CheXpert-file draft. On the fixture
vocabulary the strata labels are A-F: F (an excluded concept, like Pneumonia) is in, G (a
derived concept, like No Finding) is out."""

from collections.abc import Mapping

import pytest

from chestxpg.data.strata import StrataSource, Stratum
from chestxpg.evaluation import (
    CHEXBERT_SOURCE,
    CheckpointPin,
    CheXbertLabeler,
    CheXbertStrata,
    EvaluationError,
    LabelTables,
    LabelValue,
    StubCheXbertModel,
    chexbert_strata,
)
from tests.unit.evaluation.conftest import label, labels

PIN = CheckpointPin(source=CHEXBERT_SOURCE, revision="rev-1", sha256="cd" * 32)


def _source(
    tables: LabelTables, by_study: Mapping[str, Mapping[str, LabelValue]]
) -> CheXbertStrata:
    return CheXbertStrata(by_study, tables)


@pytest.mark.integrity
@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({"A": "positive"}, Stratum.ABNORMAL),
        ({"C": "uncertain"}, Stratum.ABNORMAL),  # uncertain counts (§8.3)
        ({"F": "positive"}, Stratum.ABNORMAL),  # the Pneumonia-like label is in
        ({"E": "uncertain", "B": "negative"}, Stratum.ABNORMAL),
        ({"G": "positive"}, Stratum.NORMAL),  # the No-Finding-like label is out
        ({"A": "negative", "D": "negative"}, Stratum.NORMAL),
        ({}, Stratum.NORMAL),  # all blank
    ],
)
def test_abnormal_if_any_strata_label_is_positive_or_uncertain(
    tables: LabelTables, values: dict[str, str], expected: Stratum
) -> None:
    assert _source(tables, {"7001": labels(**values)}).stratum("7001") is expected


def test_a_study_without_labels_has_no_stratum(tables: LabelTables) -> None:
    assert _source(tables, {"7001": labels()}).stratum("7002") is None


def test_incomplete_labels_are_refused(tables: LabelTables) -> None:
    incomplete = labels()
    del incomplete[label("F")]

    with pytest.raises(EvaluationError, match="Label F"):
        _source(tables, {"7001": incomplete})


def test_it_is_a_strata_source(tables: LabelTables) -> None:
    source: StrataSource = _source(tables, {})

    assert source.name == "chexbert-references-simulated"


def test_a_pinned_source_is_named_with_its_checkpoint_hash(tables: LabelTables) -> None:
    source = CheXbertStrata({}, tables, checkpoint=PIN)

    assert source.name == f"chexbert-references@{PIN.sha256}"


def test_the_references_are_labelled_once_in_one_batch(tables: LabelTables) -> None:
    batches: list[list[str]] = []

    class Recording(StubCheXbertModel):
        def label(self, texts: list[str]) -> list[dict[str, LabelValue]]:  # type: ignore[override]
            batches.append(list(texts))
            return super().label(texts)

    model = Recording({"Lung spot.": labels(A="positive")}, tables.all_labels)
    references = {"7001": "Lung spot.", "7002": "Clear.", "7003": "Lung spot."}

    source = chexbert_strata(CheXbertLabeler(model, tables, checkpoint=PIN), references)

    assert batches == [["Lung spot.", "Clear."]]
    assert [source.stratum(s) for s in references] == [
        Stratum.ABNORMAL,
        Stratum.NORMAL,
        Stratum.ABNORMAL,
    ]
    assert source.name == f"chexbert-references@{PIN.sha256}-simulated"  # a stub labeled them
