"""Builds the synthetic MIMIC-CXR fixtures for the M0 data pipeline (decision 0014).

Everything here is invented: no value comes from the dataset. The files use the documented
column names and layout, with subject IDs from 90000001 and study IDs from 70000001, outside
the ranges of the real IDs. Every report holds the word `zzsentinel`, so a test can show that
no report text reaches an output.

The CSVs are plain text so that they can be reviewed; `tests/fakes/mimic.py` gzips them into a
temporary data directory. The output is committed; a test rebuilds it into a temporary
directory and requires byte-identical files. After editing this file, regenerate from the
repo root:

    uv run python tests/fixtures/mimic/build_fixtures.py
"""

from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
SENTINEL = "zzsentinel"

METADATA_COLUMNS = (
    "dicom_id,subject_id,study_id,PerformedProcedureStepDescription,ViewPosition,Rows,Columns,"
    "StudyDate,StudyTime,ProcedureCodeSequence_CodeMeaning,ViewCodeSequence_CodeMeaning,"
    "PatientOrientationCodeSequence_CodeMeaning"
)
LABELS = (
    "Atelectasis",
    "Cardiomegaly",
    "Consolidation",
    "Edema",
    "Enlarged Cardiomediastinum",
    "Fracture",
    "Lung Lesion",
    "Lung Opacity",
    "No Finding",
    "Pleural Effusion",
    "Pleural Other",
    "Pneumonia",
    "Pneumothorax",
    "Support Devices",
)

PREAMBLE = f"""                                 FINAL REPORT
 EXAMINATION:  CHEST (PA AND LAT)

 INDICATION:  ___ year old with {SENTINEL} cough.

 TECHNIQUE:  Frontal and lateral views of the chest.

 COMPARISON:  None.

"""
NORMAL_REPORT = (
    PREAMBLE
    + f""" FINDINGS:

 The {SENTINEL} lungs are clear.  There is no pleural
 effusion.  The heart size is normal.

 IMPRESSION:

 No acute {SENTINEL} process.
"""
)
NO_FINDINGS_SECTION = PREAMBLE + f" IMPRESSION:\n\n No acute {SENTINEL} process.\n"
COMBINED_HEADER = PREAMBLE + f" FINDINGS AND IMPRESSION:\n\n The {SENTINEL} lungs are clear.\n"
PLACEHOLDERS_ONLY = (
    PREAMBLE + f" FINDINGS:\n\n ___ ___.\n\n IMPRESSION:\n\n No {SENTINEL} process.\n"
)
TOO_SHORT = PREAMBLE + f" FINDINGS:\n\n Clear {SENTINEL}.\n\n IMPRESSION:\n\n No process.\n"


@dataclass(frozen=True)
class Case:
    """One synthetic study: why it is here, its images, official split, labels and report."""

    subject: int
    study: int
    why: str
    views: tuple[str, ...] = ("PA",)
    split: str | None = "train"  # None: no row in the split file
    labels: dict[str, str] | None = field(default_factory=dict)  # None: no CheXpert row
    in_study_list: bool = True
    report: str | None = NORMAL_REPORT  # None: no report file


CASES = (
    # kept, train + validate
    Case(
        90000001,
        70000001,
        "PA is chosen although a lateral and an AP sort first",
        ("LATERAL", "AP", "PA"),
        labels={"No Finding": "1.0"},
    ),
    Case(
        90000001,
        70000002,
        "second study of a patient; AP only, the lowest dicom_id is chosen",
        ("AP", "AP"),
        labels={"Edema": "1.0"},
    ),
    Case(90000002, 70000003, "all labels blank: normal", split="validate"),
    Case(
        90000003,
        70000004,
        "Support Devices does not make a study abnormal",
        labels={"Support Devices": "1.0"},
    ),
    Case(
        90000004, 70000005, "uncertain Pneumonia is abnormal", ("AP",), labels={"Pneumonia": "-1.0"}
    ),
    Case(
        90000005,
        70000006,
        "a negative label is normal",
        split="validate",
        labels={"Consolidation": "0.0"},
    ),
    Case(90000006, 70000007, "positive label: abnormal", labels={"Pleural Effusion": "1.0"}),
    Case(90000007, 70000008, "positive label: abnormal", labels={"Cardiomegaly": "1.0"}),
    Case(90000008, 70000009, "normal"),
    Case(
        90000009,
        70000010,
        "uncertain label: abnormal",
        split="validate",
        labels={"Fracture": "-1.0"},
    ),
    # kept, official test
    Case(
        90000010,
        70000011,
        "first of two test studies of one patient",
        split="test",
        labels={"Lung Opacity": "-1.0"},
    ),
    Case(90000010, 70000012, "second of two test studies of one patient", ("AP",), split="test"),
    Case(90000011, 70000013, "test, normal", split="test"),
    Case(90000012, 70000014, "test, abnormal", split="test", labels={"Atelectasis": "1.0"}),
    # removed, one per flow step
    Case(90000013, 70000015, "lateral only: no frontal image", ("LATERAL",)),
    Case(90000014, 70000016, "no row in the split file", split=None),
    Case(90000015, 70000017, "not in the study list", in_study_list=False),
    Case(90000016, 70000018, "no report file", report=None),
    Case(90000017, 70000019, "no Findings section", report=NO_FINDINGS_SECTION),
    Case(90000018, 70000020, "FINDINGS AND IMPRESSION header", report=COMBINED_HEADER),
    Case(90000019, 70000021, "Findings only placeholders", report=PLACEHOLDERS_ONLY),
    Case(90000020, 70000022, "Findings under three words", report=TOO_SHORT),
    Case(90000021, 70000023, "no CheXpert row", labels=None),
    # a subject in the official test split and in train: the train study is removed
    Case(90000022, 70000024, "official test side of an overlapping subject", split="test"),
    Case(90000022, 70000025, "official train side of an overlapping subject"),
)


def dicom_id(case: Case, index: int) -> str:
    return f"{case.study:08x}-{index:08x}-0000aaaa-0000bbbb-0000cccc"


def build(out: Path) -> list[Path]:
    """Write the fixture files under `out`; return the written paths."""
    metadata = [METADATA_COLUMNS]
    split = ["dicom_id,study_id,subject_id,split"]
    chexpert = ["subject_id,study_id," + ",".join(LABELS)]
    studies = ["subject_id,study_id,path"]
    written: list[Path] = []
    for case in CASES:
        report_path = f"files/p{str(case.subject)[:2]}/p{case.subject}/s{case.study}.txt"
        for index, view in enumerate(case.views, start=1):
            dicom = dicom_id(case, index)
            metadata.append(
                f"{dicom},{case.subject},{case.study},CHEST (PA AND LAT),{view},3056,2544,"
                f"21000101,120000.000,Chest,postero-anterior,Erect"
            )
            if case.split is not None:
                split.append(f"{dicom},{case.study},{case.subject},{case.split}")
        if case.labels is not None:
            values = ",".join(case.labels.get(label, "") for label in LABELS)
            chexpert.append(f"{case.subject},{case.study},{values}")
        if case.in_study_list:
            studies.append(f"{case.subject},{case.study},{report_path}")
        if case.report is not None:
            written.append(_write(out / report_path, case.report))
    for name, lines in (
        ("mimic-cxr-2.0.0-metadata.csv", metadata),
        ("mimic-cxr-2.0.0-split.csv", split),
        ("mimic-cxr-2.0.0-chexpert.csv", chexpert),
        ("cxr-study-list.csv", studies),
    ):
        written.append(_write(out / name, "\n".join(lines) + "\n"))
    return written


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


if __name__ == "__main__":
    paths = build(HERE)
    print(f"wrote {len(paths)} fixtures under {HERE}")
