"""Synthetic MIMIC-CXR data directories for the M0 pipeline tests (decision 0014).

`install_fixture` gzips the hand-reviewed files of `tests/fixtures/mimic/`; `write_cohort`
generates a larger synthetic cohort. Both write only under the directory they are given, and
no value comes from the dataset.
"""

import gzip
import shutil
from pathlib import Path

from tests.conftest import FIXTURES_DIR

MIMIC_FIXTURES = FIXTURES_DIR / "mimic"
SENTINEL = "zzsentinel"
METADATA_FILE = "mimic-cxr-2.0.0-metadata.csv.gz"
SPLIT_FILE = "mimic-cxr-2.0.0-split.csv.gz"
CHEXPERT_FILE = "mimic-cxr-2.0.0-chexpert.csv.gz"
STUDY_LIST_FILE = "cxr-study-list.csv.gz"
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
REPORT = f" FINDINGS:\n\n The {SENTINEL} lungs are clear.\n\n IMPRESSION:\n\n No process.\n"


def write_gz(path: Path, text: str) -> Path:
    """`text` as a gzip file at `path`, with a fixed timestamp (bytes do not vary by run)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as gz:
        gz.write(text.encode("utf-8"))
    return path


def install_fixture(data_dir: Path) -> Path:
    """The committed synthetic fixture as a data directory: gzipped CSVs and report files."""
    for name in (METADATA_FILE, SPLIT_FILE, CHEXPERT_FILE, STUDY_LIST_FILE):
        plain = MIMIC_FIXTURES / name.removesuffix(".gz")
        write_gz(data_dir / name, plain.read_text(encoding="utf-8"))
    shutil.copytree(MIMIC_FIXTURES / "files", data_dir / "files")
    return data_dir


def write_cohort(data_dir: Path, *, dev_patients: int, test_patients: int) -> Path:
    """A generated cohort: each patient has a PA study; every third patient also has an AP
    study; every fourth patient's first study is abnormal; official test patients come after
    the train and validate ones."""
    metadata = ["dicom_id,subject_id,study_id,ViewPosition"]
    split = ["dicom_id,study_id,subject_id,split"]
    chexpert = ["subject_id,study_id," + ",".join(LABELS)]
    studies = ["subject_id,study_id,path"]
    study = 70000000
    for index in range(dev_patients + test_patients):
        subject = 90000000 + index
        official = "test" if index >= dev_patients else ("validate" if index % 5 == 0 else "train")
        for visit in range(2 if index % 3 == 0 else 1):
            study += 1
            dicom = f"{study:08x}-00000001-0000aaaa-0000bbbb-0000cccc"
            abnormal = index % 4 == 0 and visit == 0
            values = ["1.0" if abnormal and label == "Edema" else "" for label in LABELS]
            report_path = f"files/p{str(subject)[:2]}/p{subject}/s{study}.txt"
            metadata.append(f"{dicom},{subject},{study},{'PA' if visit == 0 else 'AP'}")
            split.append(f"{dicom},{study},{subject},{official}")
            chexpert.append(f"{subject},{study}," + ",".join(values))
            studies.append(f"{subject},{study},{report_path}")
            report = data_dir / report_path
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_bytes(REPORT.encode("utf-8"))
    for name, lines in (
        (METADATA_FILE, metadata),
        (SPLIT_FILE, split),
        (CHEXPERT_FILE, chexpert),
        (STUDY_LIST_FILE, studies),
    ):
        write_gz(data_dir / name, "\n".join(lines) + "\n")
    return data_dir
