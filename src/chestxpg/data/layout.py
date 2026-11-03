"""File names and relative paths of MIMIC-CXR-JPG 2.1.0 and MIMIC-CXR 2.1.0 (decision 0014).

The JPG directory holds the metadata, split and CheXpert files; image paths are relative to it.
The reports directory holds the study list and the reports under `files/`; report paths are
relative to it. Paths use forward slashes: they are written to manifests and download lists.
"""

METADATA_FILE = "mimic-cxr-2.0.0-metadata.csv.gz"
SPLIT_FILE = "mimic-cxr-2.0.0-split.csv.gz"
CHEXPERT_FILE = "mimic-cxr-2.0.0-chexpert.csv.gz"
STUDY_LIST_FILE = "cxr-study-list.csv.gz"


def _patient_dir(subject_id: str) -> str:
    """`files/pXX/p<subject_id>`: XX is the subject ID's first two digits."""
    return f"files/p{subject_id[:2]}/p{subject_id}"


def report_path(subject_id: str, study_id: str) -> str:
    return f"{_patient_dir(subject_id)}/s{study_id}.txt"


def image_path(subject_id: str, study_id: str, dicom_id: str) -> str:
    return f"{_patient_dir(subject_id)}/s{study_id}/{dicom_id}.jpg"
