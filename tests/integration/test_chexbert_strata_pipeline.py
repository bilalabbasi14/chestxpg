"""CheXbert strata plugged into the M0 pipeline (spec v0.7 §8.3; decision 0014 "When CheXbert
runs: pass a new StrataSource"): the references' Findings, read through the data module from
the synthetic fixture, are labelled by a stub labeler, and `prepare` takes the strata from it
instead of the CheXpert label file."""

import csv
import json
from pathlib import Path

import pytest

from chestxpg.data import hashing, outputs, pipeline
from chestxpg.data.findings import FindingsStatus, extract_findings
from chestxpg.data.readers import read_report, read_study_list
from chestxpg.evaluation import (
    CheXbertLabeler,
    LabelTables,
    LabelValue,
    StubCheXbertModel,
    chexbert_strata,
)
from chestxpg.vocab import load_vocabulary
from tests.conftest import SPEC_VOCAB_PATH
from tests.fakes.mimic import STUDY_LIST_FILE, install_fixture

pytestmark = pytest.mark.integrity

VOCAB = load_vocabulary(SPEC_VOCAB_PATH)
TABLES = LabelTables.from_vocabulary(VOCAB)
NORMAL_IN_THE_LABEL_FILE = ("70000003", "70000004", "70000006")  # in the fixture's CheXpert file


def _references(reports: Path) -> dict[str, str]:
    """Each listed study's Findings, keyed by study ID, as the pipeline would extract them."""
    texts: dict[str, str] = {}
    for row in read_study_list(reports / STUDY_LIST_FILE):
        report = read_report(reports, row.subject_id, row.study_id, hashing.TEST_HASH_KEY)
        if report is None:
            continue
        findings = extract_findings(report.text)
        if findings.status is FindingsStatus.OK and findings.text is not None:
            texts[row.study_id] = findings.text
    return texts


def _strata(out: Path) -> dict[str, str]:
    rows: dict[str, str] = {}
    for split in ("pilot", "confirm", "test", "pool"):
        with (out / f"manifest_{split}.csv").open(encoding="utf-8", newline="") as handle:
            rows.update({r["study_id"]: r["stratum"] for r in csv.DictReader(handle)})
    return rows


def test_prepare_takes_the_strata_from_chexbert_labels_of_the_references(
    tmp_path: Path,
) -> None:
    dirs = install_fixture(tmp_path / "data")
    references = _references(dirs.reports)
    # The fixture's reports share one Findings text; the stub calls it uncertain Edema.
    edema = {name: LabelValue.BLANK for name in TABLES.all_labels} | {"Edema": LabelValue.UNCERTAIN}
    model = StubCheXbertModel(dict.fromkeys(references.values(), edema), TABLES.all_labels)
    source = chexbert_strata(CheXbertLabeler(model, TABLES), references)
    out = tmp_path / "out"

    pipeline.prepare(
        dirs.jpg,
        dirs.reports,
        out,
        VOCAB,
        seed=20261107,
        hash_key=hashing.TEST_HASH_KEY,
        pilot_size=2,
        confirm_size=2,
        strata=source,
    )

    strata = _strata(out)
    assert set(strata.values()) == {"abnormal"}  # from the labeler, not from the file
    assert all(strata[s] == "abnormal" for s in NORMAL_IN_THE_LABEL_FILE)
    metadata = json.loads((out / outputs.METADATA_FILE).read_text(encoding="utf-8"))
    assert metadata["strata_source"] == source.name == "chexbert-references-simulated"
