"""Compare the smoke runs with the public NIH ChestX-ray14 labels, once (decision 0017 amendment
2026-11-13).

    python scripts/compare_smoke_labels.py --images <smoke image folder> \\
        --labels <NIH Data_Entry_2017.csv> --nih-images <NIH image folder> \\
        --runs <the smoke script's --out folder>

A sanity check, not an evaluation: nothing it prints is a result, and it changes no prompt
(the wording is tuned on PILOT counts only, spec v0.7 §9.4). For each smoke image it finds the
NIH file it was copied from (by its name, or under --nih-images by size and then content),
reads that file's labels, and prints them next to three lists of concepts:
- arm D's reads: every concept a region read, zoom or yes/no answer asserted present
  (definite or probable);
- arm D's report: the concepts its finding sentences cite;
- arm A's text: the vocabulary's terms for a concept (display name, synonyms) in its findings,
  outside any sentence that holds a negation cue, the longest term first. This is a keyword
  match, so it misses words the vocabulary does not list (such as "pacemaker").
Then it counts each concept over the images, the NIH labels mapped by NIH_TO_CONCEPT; a label
without a concept is listed, not counted.

The runs are, per arm, the latest smoke run under --runs that holds every image.

**Public data only.** A path that names MIMIC is refused, and the labels file must have NIH's
columns. It writes nothing, and it prints run and file names, never paths.
"""

import argparse
import csv
import hashlib
import re
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from chestxpg.arms import load_single_pass_run
from chestxpg.enums import Assertion
from chestxpg.models import ImageStore, ModelConfigError
from chestxpg.state import SentenceKind, State
from chestxpg.tracing import load_run
from chestxpg.vocab import Vocabulary, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v0.2.yaml"

NIH_NAME = re.compile(r"^\d{8}_\d{3}\.png$")
IMAGE_INDEX = "Image Index"
FINDING_LABELS = "Finding Labels"
NO_FINDING = "No Finding"
# NIH labels with a direct concept, for this check only. Emphysema, Fibrosis, Hernia,
# Pleural_Thickening and Pneumonia have none and are listed, not counted.
NIH_TO_CONCEPT = {
    "Atelectasis": "ATELECTASIS",
    "Cardiomegaly": "CARDIOMEGALY",
    "Consolidation": "CONSOLIDATION",
    "Edema": "EDEMA",
    "Effusion": "PLEURAL_EFFUSION",
    "Infiltration": "LUNG_OPACITY",
    "Mass": "LUNG_LESION",
    "Nodule": "LUNG_LESION",
    "Pneumothorax": "PNEUMOTHORAX",
}
PRESENT = (Assertion.PRESENT_DEFINITE, Assertion.PRESENT_PROBABLE)
NONE = "-"
NOT_FOUND = "not found"


class Refused(ValueError):
    pass


# ---------------------------------------------------------------------------
# the images' NIH files and labels
# ---------------------------------------------------------------------------


def nih_names(images: ImageStore, nih_images: Path | None) -> dict[str, str | None]:
    """Each image (by its file hash) -> the NIH file name it was copied from, or None. A file
    named as in NIH is taken at its name; otherwise the files under `nih_images` of the same
    size are hashed until one matches."""
    names: dict[str, str | None] = {}
    by_size: dict[int, set[str]] = {}
    for ref in images.refs():
        path = images.path(ref)
        names[ref] = path.name if NIH_NAME.match(path.name) else None
        if names[ref] is None:
            by_size.setdefault(path.stat().st_size, set()).add(ref)
    missing = sum(len(refs) for refs in by_size.values())
    if missing and nih_images is not None:
        for candidate in nih_images.rglob("*.png"):
            refs = by_size.get(candidate.stat().st_size)
            if not refs or not candidate.is_file():
                continue
            digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
            if digest in refs and names[digest] is None:
                names[digest] = candidate.name
                missing -= 1
                if not missing:
                    break
    return names


def read_labels(path: Path) -> dict[str, list[str]]:
    """NIH file name -> its labels. Raises `Refused` for a file without NIH's columns."""
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames or []
        if IMAGE_INDEX not in columns or FINDING_LABELS not in columns:
            raise Refused(
                f"--labels has no {IMAGE_INDEX!r} and {FINDING_LABELS!r} columns: give NIH's "
                "Data_Entry_2017.csv"
            )
        return {row[IMAGE_INDEX]: row[FINDING_LABELS].split("|") for row in reader}


# ---------------------------------------------------------------------------
# what each arm found
# ---------------------------------------------------------------------------


def graph_concepts(state: State) -> tuple[set[str], set[str]]:
    """Arm D: the concepts its reads asserted present, and those its finding sentences cite."""
    reads = {e.concept for e in state.evidence if e.assertion in PRESENT}
    by_id = {e.entry_id: e for e in state.evidence}
    reported: set[str] = set()
    for sentence in state.report.sentences if state.report else []:
        if sentence.kind is SentenceKind.FINDING:
            reported |= {by_id[i].concept for i in sentence.entry_ids if i in by_id}
    return reads, reported


def _word(term: str) -> str:
    return rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])"


def text_concepts(text: str, vocabulary: Vocabulary) -> set[str]:
    """Arm A: the concepts whose terms its text names outside negated sentences."""
    terms = sorted(
        (
            (term.lower(), concept_id)
            for concept_id in vocabulary.active_concept_ids()
            for concept in [vocabulary.concept(concept_id)]
            for term in [concept.display, *concept.synonyms]
            if term
        ),
        key=lambda pair: -len(pair[0]),
    )
    cues = [cue.lower() for cue in vocabulary.negation_cues()]
    found: set[str] = set()
    for sentence in re.split(r"[.;\n]+", text.lower()):
        if any(re.search(_word(cue), sentence) for cue in cues):
            continue
        for term, concept_id in terms:
            if re.search(_word(term), sentence):
                found.add(concept_id)
                sentence = re.sub(_word(term), " ", sentence)
    return found


# ---------------------------------------------------------------------------
# the runs
# ---------------------------------------------------------------------------


def _latest(
    runs: Path, prefix: str, load: Callable[[Path], Any], refs: list[str]
) -> tuple[str, dict[str, Any]] | None:
    """The latest run of `prefix` that holds every image: its name and its studies by hash."""
    for run_dir in sorted((p for p in runs.glob(f"{prefix}*") if p.is_dir()), reverse=True):
        studies = {s.study_hash: s for s in load(run_dir).studies}
        if all(ref in studies for ref in refs):
            return run_dir.name, studies
    return None


def _joined(values: Sequence[str]) -> str:
    return ", ".join(values) or NONE


def _table(rows: list[list[str]]) -> list[str]:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return [
        "  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]


def _refuse_mimic(paths: Sequence[Path | None]) -> None:
    for path in paths:
        if path is not None and "mimic" in str(path).lower():
            raise Refused("a path names MIMIC: this check takes public data only")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare the smoke runs with the NIH labels.")
    parser.add_argument("--images", type=Path, required=True, help="the smoke image folder")
    parser.add_argument("--labels", type=Path, required=True, help="NIH's Data_Entry_2017.csv")
    parser.add_argument(
        "--nih-images", type=Path, help="the NIH image folder, to find renamed copies"
    )
    parser.add_argument("--runs", type=Path, required=True, help="the smoke runs' folder")
    args = parser.parse_args(argv)

    try:
        _refuse_mimic([args.images, args.labels, args.nih_images, args.runs])
        vocabulary = load_vocabulary(DEFAULT_VOCABULARY)
        images = ImageStore.from_directory(args.images)
        refs = sorted(images.refs(), key=lambda r: images.path(r).name)
        labels = read_labels(args.labels)
        graph = _latest(args.runs, "smoke-D-", load_run, refs)
        if graph is None:
            raise Refused("--runs holds no smoke-D-* run of these images")
        single = _latest(args.runs, "smoke-A-", load_single_pass_run, refs)
    except (Refused, ModelConfigError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    names = nih_names(images, args.nih_images)

    print("SANITY CHECK ONLY: NIH labels next to the smoke runs; not an evaluation, and")
    print("nothing here is a result.")
    print(f"arm D run: {graph[0]}; arm A run: {single[0] if single else 'none'}")
    print(f"images: {len(refs)}")
    print("")

    rows = [["image", "NIH file", "NIH labels", "arm D reads", "arm D report", "arm A text"]]
    nih: dict[str, list[str]] = {}
    found: dict[str, tuple[set[str], set[str], set[str]]] = {}
    for ref in refs:
        name = names[ref]
        nih[ref] = labels.get(name, []) if name else []
        reads, reported = graph_concepts(graph[1][ref].final_state)
        text = text_concepts(single[1][ref].findings or "", vocabulary) if single else set()
        found[ref] = (reads, reported, text)
        order = vocabulary.concept_ids()
        rows.append(
            [
                images.path(ref).stem,
                name or NOT_FOUND,
                _joined(nih[ref]),
                *(_joined([c for c in order if c in concepts]) for concepts in found[ref]),
            ]
        )
    print("\n".join(_table(rows)))
    print("")

    mapped = ", ".join(f"{label} -> {concept}" for label, concept in NIH_TO_CONCEPT.items())
    print(f"NIH label -> concept, for the counts: {mapped}")
    counts = [["concept", "NIH", "D reads", "D report", "A text"]]
    labelled = set(NIH_TO_CONCEPT.values())
    for concept in vocabulary.active_concept_ids():
        nih_count = sum(
            any(NIH_TO_CONCEPT.get(label) == concept for label in nih[ref]) for ref in refs
        )
        counts.append(
            [
                concept,
                str(nih_count) if concept in labelled else NONE,
                *(str(sum(concept in found[ref][i] for ref in refs)) for i in range(3)),
            ]
        )
    print("\n".join(_table(counts)))
    others = Counter(
        label
        for ref in refs
        for label in nih[ref]
        if label not in NIH_TO_CONCEPT and label != NO_FINDING
    )
    print(f"NIH '{NO_FINDING}': {sum(NO_FINDING in nih[ref] for ref in refs)} of {len(refs)}")
    listed = ", ".join(f"{label} {n}" for label, n in sorted(others.items())) or "none"
    print(f"NIH labels without a concept (not counted): {listed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
