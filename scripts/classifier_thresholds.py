"""The second-read classifier's thresholds, chosen on PILOT by a fixed rule (spec v0.8 §20 #39;
researcher decisions 2026-11-24, M3-39-rule and its amendment M3-39-amend), without evaluators.

    UV_PROJECT_ENVIRONMENT=.venv-models uv run python scripts/classifier_thresholds.py \\
        --config <models.yaml> --manifest-dir <dir> --jpg-dir <dir> [--json]

The classifier of the model configuration reads the full image of every PILOT study. For each
label of the classifier table it counts the studies whose CheXpert label for the label's
concept is positive or uncertain (the reference), and the studies the classifier flags at the
placeholder threshold (probability >= 0.5). The rule:

- a label with at least 10 reference positives keeps 0.5 when it flags between 0.5x and 2x as
  many studies as the reference; otherwise its threshold is the multiple of 0.05 whose flagged
  count is closest to the reference count (ties: the one nearer 0.5);
- a label with fewer than 10 reference positives is too rare to fit: it takes the shared
  threshold, the one most of the labels with at least 10 positives have (ties: the one nearer
  0.5; 0.5 if there is none). Amended so (M3-39-amend) because on PILOT 0.5 flagged 55-91 of
  150 studies for every label.

The script prints the counts and the thresholds the rule gives; it changes no file. PILOT only:
thresholds are never chosen on another split, nor on evaluator scores. Every manifest row's
study hash is checked against the key (CHESTXPG_HASH_KEY or the git-ignored file
.chestxpg-hash-key) before any image or label is read. It prints counts and fixed names only
(classifier labels, concept IDs): never study IDs, hashes, probabilities per study or paths.
"""

import argparse
import json
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from chestxpg.data import DataFileError, layout, load_hash_key
from chestxpg.data.hashing import HASH_KEY_FILE, study_hash
from chestxpg.data.outputs import MANIFEST_FILES
from chestxpg.data.readers import read_chexpert
from chestxpg.data.references import read_manifest
from chestxpg.data.strata import chexpert_label_columns
from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    ClassifierTableError,
    load_classifier_table,
)
from chestxpg.models import BackendsConfig, BackendUnavailable, ModelConfigError
from chestxpg.models.classifier import ClassifierModel, load_xrv
from chestxpg.models.config import ClassifierConfig
from chestxpg.vocab import VocabularyError, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
CLASSIFIER_TABLE = REPO_ROOT / DEFAULT_CLASSIFIER_TABLE
MANIFEST_DIR_VARIABLE = "CHESTXPG_MANIFEST_DIR"
JPG_DIR_VARIABLE = "CHESTXPG_JPG_DIR"
SPLIT = "pilot"
# a positive or uncertain CheXpert label names the finding (as the pilot counts, O2)
REFERENCE_VALUES = (1.0, -1.0)
# the rule (researcher decisions 2026-11-24, M3-39-rule and M3-39-amend)
PLACEHOLDER = 0.5
MIN_POSITIVES = 10
LOW, HIGH = 0.5, 2.0
STEP = 0.05

CLASSIFIER_LOADER: Callable[[ClassifierConfig], ClassifierModel] = load_xrv


def load_image(path: Path) -> Any:
    """The image file as an RGB Pillow image, as the classifier backend reads it."""
    from PIL import Image  # the `models` extra

    with Image.open(path) as opened:
        return opened.convert("RGB")


IMAGE_LOADER: Callable[[Path], Any] = load_image


class Refused(Exception):
    pass


@dataclass(frozen=True)
class LabelChoice:
    label: str
    concept: str
    reference: int
    flagged_at_placeholder: int
    threshold: float
    flagged_at_threshold: int
    reason: str


def _flagged(probabilities: Sequence[float], threshold: float) -> int:
    return sum(p >= threshold for p in probabilities)


def candidates() -> list[float]:
    """The thresholds the rule may choose: the multiples of STEP strictly inside (0, 1)."""
    steps = round(1 / STEP)
    return [round(n * STEP, 2) for n in range(1, steps)]


def choose(
    label: str,
    concept: str,
    probabilities: Sequence[float],
    reference: int,
    shared: float = PLACEHOLDER,
) -> LabelChoice:
    """The rule's threshold for one label, given its probability on every study, the number
    of studies the reference names it in, and the shared threshold for rare labels."""
    at_placeholder = _flagged(probabilities, PLACEHOLDER)
    if reference < MIN_POSITIVES:
        threshold = shared
        reason = f"shared: fewer than {MIN_POSITIVES} reference positives"
    elif LOW * reference <= at_placeholder <= HIGH * reference:
        threshold, reason = PLACEHOLDER, f"kept: flags {LOW}x-{HIGH}x the reference"
    else:
        threshold = min(
            candidates(),
            key=lambda t: (abs(_flagged(probabilities, t) - reference), abs(t - PLACEHOLDER)),
        )
        reason = "matched to the reference count"
    return LabelChoice(
        label=label,
        concept=concept,
        reference=reference,
        flagged_at_placeholder=at_placeholder,
        threshold=threshold,
        flagged_at_threshold=_flagged(probabilities, threshold),
        reason=reason,
    )


def shared_threshold(fitted: Sequence[float]) -> float:
    """The threshold most of the fitted labels have (ties: the one nearer 0.5); 0.5 for none."""
    if not fitted:
        return PLACEHOLDER
    return min(set(fitted), key=lambda t: (-fitted.count(t), abs(t - PLACEHOLDER)))


def choose_all(
    labels: Sequence[tuple[str, str, Sequence[float], int]],
) -> list[LabelChoice]:
    """The rule for every label: (label, concept, probabilities, reference) each. The labels
    with at least MIN_POSITIVES positives first; the rarer ones take their shared threshold."""
    fitted = {
        label: choose(label, concept, probabilities, reference)
        for label, concept, probabilities, reference in labels
        if reference >= MIN_POSITIVES
    }
    shared = shared_threshold([c.threshold for c in fitted.values()])
    return [
        fitted.get(label) or choose(label, concept, probabilities, reference, shared)
        for label, concept, probabilities, reference in labels
    ]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Classifier thresholds on PILOT (§20 #39).")
    parser.add_argument("--config", type=Path, required=True, help="the model configuration")
    parser.add_argument(
        "--manifest-dir",
        type=Path,
        help=f"holds the split manifests; default: ${MANIFEST_DIR_VARIABLE}",
    )
    parser.add_argument(
        "--jpg-dir",
        type=Path,
        help=f"MIMIC-CXR-JPG, the images' root; default: ${JPG_DIR_VARIABLE}",
    )
    parser.add_argument("--json", action="store_true", help="print the counts as JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        summary = _summary(args)
    except Refused as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (
        DataFileError,
        ClassifierTableError,
        VocabularyError,
        ModelConfigError,
        BackendUnavailable,
        ValueError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:  # its message would hold a path
        print(f"error: a file cannot be read ({type(error).__name__})", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2) if args.json else _text(summary))
    return 0


def _directory(given: Path | None, flag: str, variable: str) -> Path:
    value = given or os.environ.get(variable)
    if not value:
        raise Refused(f"give {flag} or set {variable}")
    return Path(value)


def _summary(args: argparse.Namespace) -> dict[str, Any]:
    manifest_dir = _directory(args.manifest_dir, "--manifest-dir", MANIFEST_DIR_VARIABLE)
    jpg_dir = _directory(args.jpg_dir, "--jpg-dir", JPG_DIR_VARIABLE)
    hash_key = load_hash_key(os.environ, REPO_ROOT / HASH_KEY_FILE)
    vocabulary = load_vocabulary(DEFAULT_VOCABULARY)
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    config = BackendsConfig.from_file(args.config).classifier
    if config is None:
        raise Refused("the model configuration has no classifier")

    manifest = manifest_dir / MANIFEST_FILES[SPLIT]
    rows = read_manifest(manifest)
    for line, row in enumerate(rows, start=2):
        if study_hash(row.study_id, hash_key) != row.study_hash:
            raise Refused(f"{manifest.name}: line {line}: the study hash does not match the key")
    for line, row in enumerate(rows, start=2):
        if not (jpg_dir / row.image_path).is_file():
            raise Refused(f"the image of the study at manifest line {line} is missing")
    columns = sorted(chexpert_label_columns(vocabulary))
    labels = {r.study_id: r.labels for r in read_chexpert(jpg_dir / layout.CHEXPERT_FILE, columns)}
    if any(row.study_id not in labels for row in rows):
        raise DataFileError(f"a PILOT study has no row in {layout.CHEXPERT_FILE}")

    model = CLASSIFIER_LOADER(config)
    missing = sorted(set(table) - set(model.labels))
    if missing:
        raise Refused(f"the classifier gives no output for the table labels {missing}")
    probabilities: dict[str, list[float]] = {label: [] for label in table}
    for row in rows:
        out = model.predict(IMAGE_LOADER(jpg_dir / row.image_path))
        for label in table:
            probabilities[label].append(out[label])

    inputs = []
    for label, mapping in sorted(table.items()):
        chexpert = vocabulary.concept(mapping.concept).chexpert_label
        reference = sum(labels[row.study_id].get(chexpert) in REFERENCE_VALUES for row in rows)
        inputs.append((label, mapping.concept, probabilities[label], reference))
    choices = choose_all(inputs)
    return {
        "split": SPLIT.upper(),
        "studies": len(rows),
        "rule": {
            "placeholder": PLACEHOLDER,
            "min_positives": MIN_POSITIVES,
            "kept_between": [LOW, HIGH],
            "step": STEP,
        },
        "labels": [asdict(choice) for choice in choices],
    }


def _text(summary: dict[str, Any]) -> str:
    lines = [
        f"classifier thresholds: {summary['split']}, {summary['studies']} studies "
        "(reference: CheXpert label positive or uncertain; flagged: probability >= threshold)",
        "",
        f"{'label':28} {'concept':28} {'reference':>9} {'at 0.5':>7} {'threshold':>9} "
        f"{'flagged':>8}  reason",
    ]
    for c in summary["labels"]:
        lines.append(
            f"{c['label']:28} {c['concept']:28} {c['reference']:>9} "
            f"{c['flagged_at_placeholder']:>7} {c['threshold']:>9.2f} "
            f"{c['flagged_at_threshold']:>8}  {c['reason']}"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
