"""Compare the smoke runs with the public NIH ChestX-ray14 labels, once (decision 0017 amendment
2026-11-13).

    python scripts/compare_smoke_labels.py --images <smoke image folder> \\
        --labels <NIH Data_Entry_2017.csv> --nih-images <NIH image folder> \\
        --runs <the smoke script's --out folder> [--set <template set name>]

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
without a concept is listed, not counted. For a concept with an NIH label, each arm's count
reads "on NIH-labelled images / on the others" (decision 0020 amendment 2026-11-20).

The runs are, per arm, the newest smoke run under --runs that holds every image, by the time
stamp that ends its name; with --set, arm D's is the newest run of that named template set
(`smoke-D-<set>-*`). It prints the VLM arm D's manifest records, so a folder per VLM gives the
comparison per model and set.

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
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v0.3.yaml"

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
INDETERMINATE = Assertion.INDETERMINATE
FINDINGS = (*PRESENT, INDETERMINATE)  # most certain first, as the writer orders them
NONE = "-"
NOT_FOUND = "not found"
NOT_RECORDED = "not recorded"
QUALITY_FLAGS = "quality_flags"  # the smoke script's manifest key: advisory or hedge
QUALITY_FLAGS_IGNORED = "quality_flags_ignored"  # its earlier diagnostic's key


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


def graph_concepts(state: State) -> tuple[set[str], set[str], set[str]]:
    """Arm D: the concepts its evidence asserts present; those of its finding sentences that
    state them present (definite or probable); and those of its "Possible ..." sentences.
    A sentence states the least certain assertion of the entries it cites, as the writer
    writes it."""
    reads = {e.concept for e in state.evidence if e.assertion in PRESENT}
    by_id = {e.entry_id: e for e in state.evidence}
    reported: set[str] = set()
    possible: set[str] = set()
    for sentence in state.report.sentences if state.report else []:
        if sentence.kind is not SentenceKind.FINDING:
            continue
        cited = [by_id[i] for i in sentence.entry_ids if i in by_id]
        stated = [e.assertion for e in cited if e.assertion in FINDINGS]
        if not stated:
            continue
        target = possible if max(stated, key=FINDINGS.index) is INDETERMINATE else reported
        target |= {e.concept for e in cited}
    return reads, reported, possible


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


def _stamp(run_dir: Path) -> tuple[str, str]:
    """A run's time stamp, the last part of its name (`smoke-D-[<set>-]<stamp>`), then its
    name: a named set's run would sort after an unnamed one by name alone."""
    return run_dir.name.rsplit("-", 1)[-1], run_dir.name


def _latest(
    runs: Path, prefix: str, load: Callable[[Path], Any], refs: list[str]
) -> tuple[str, Any] | None:
    """The newest run of `prefix` that holds every image: its name and the loaded run."""
    for run_dir in sorted((p for p in runs.glob(f"{prefix}*") if p.is_dir()), key=_stamp)[::-1]:
        run = load(run_dir)
        if all(ref in {s.study_hash for s in run.studies} for ref in refs):
            return run_dir.name, run
    return None


def _studies(run: Any) -> dict[str, Any]:
    return {s.study_hash: s for s in run.studies}


def _vlm(run: Any) -> str:
    """The VLM a run's manifest records."""
    models = run.manifest.config.get("models") or {}
    return str((models.get("vlm") or {}).get("model_id") or NOT_RECORDED)


def _quality_flags(run: Any) -> str:
    """What arm D's quality flags did, as its manifest records it."""
    config = run.manifest.config
    if QUALITY_FLAGS in config:
        return str(config[QUALITY_FLAGS])
    if config.get(QUALITY_FLAGS_IGNORED):
        return "ignored (diagnostic run)"
    return NOT_RECORDED


def _joined(values: Sequence[str]) -> str:
    return ", ".join(values) or NONE


def _table(rows: list[list[str]]) -> list[str]:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return [
        "  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]


def count_rows(
    vocabulary: Vocabulary,
    refs: Sequence[str],
    nih: dict[str, list[str]],
    found: dict[str, tuple[set[str], set[str], set[str], set[str]]],
) -> list[list[str]]:
    """Per active concept: the images NIH labels with it, then per column (arm D's reads, its
    report's stated and possible sentences, arm A's text) the images called on, as "on
    NIH-labelled images / on the others", or, for a concept without an NIH label, the images
    called on."""
    labelled = set(NIH_TO_CONCEPT.values())
    rows = [["concept", "NIH", "D reads", "D report", "D possible", "A text"]]
    for concept in vocabulary.active_concept_ids():
        positive = {
            ref for ref in refs if any(NIH_TO_CONCEPT.get(label) == concept for label in nih[ref])
        }
        cells = []
        for i in range(4):
            called = {ref for ref in refs if concept in found[ref][i]}
            if concept in labelled:
                cells.append(f"{len(called & positive)}/{len(called - positive)}")
            else:
                cells.append(str(len(called)))
        rows.append([concept, str(len(positive)) if concept in labelled else NONE, *cells])
    return rows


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
    parser.add_argument(
        "--set",
        help="compare the newest arm D run of this named template set (smoke-D-<set>-*); "
        "default: the newest arm D run",
    )
    args = parser.parse_args(argv)

    prefix = f"smoke-D-{args.set}-" if args.set else "smoke-D-"
    try:
        _refuse_mimic([args.images, args.labels, args.nih_images, args.runs])
        vocabulary = load_vocabulary(DEFAULT_VOCABULARY)
        images = ImageStore.from_directory(args.images)
        refs = sorted(images.refs(), key=lambda r: images.path(r).name)
        labels = read_labels(args.labels)
        graph_run = _latest(args.runs, prefix, load_run, refs)
        if graph_run is None:
            raise Refused(f"--runs holds no {prefix}* run of these images")
        single_run = _latest(args.runs, "smoke-A-", load_single_pass_run, refs)
    except (Refused, ModelConfigError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    names = nih_names(images, args.nih_images)
    graph = (graph_run[0], _studies(graph_run[1]))
    single = (single_run[0], _studies(single_run[1])) if single_run else None

    print("SANITY CHECK ONLY: NIH labels next to the smoke runs; not an evaluation, and")
    print("nothing here is a result.")
    print(f"arm D run: {graph[0]}; arm A run: {single[0] if single else 'none'}")
    print(f"vlm: {_vlm(graph_run[1])}")
    print(f"quality flags: {_quality_flags(graph_run[1])}")
    print(f"images: {len(refs)}")
    print("")

    rows = [
        [
            "image",
            "NIH file",
            "NIH labels",
            "arm D reads",
            "arm D report",
            "arm D possible",
            "arm A text",
        ]
    ]
    nih: dict[str, list[str]] = {}
    found: dict[str, tuple[set[str], set[str], set[str], set[str]]] = {}
    for ref in refs:
        name = names[ref]
        nih[ref] = labels.get(name, []) if name else []
        reads, reported, possible = graph_concepts(graph[1][ref].final_state)
        text = text_concepts(single[1][ref].findings or "", vocabulary) if single else set()
        found[ref] = (reads, reported, possible, text)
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
    print(
        "D and A columns: images called on NIH-labelled images / on the others; a concept "
        f"without an NIH label ({NONE}): images called"
    )
    print(
        "D reads: the evidence's present entries; D report: the concepts its sentences state "
        'present (definite or probable); D possible: the concepts of its "Possible ..." '
        "sentences (indeterminate)"
    )
    print("\n".join(_table(count_rows(vocabulary, refs, nih, found))))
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
