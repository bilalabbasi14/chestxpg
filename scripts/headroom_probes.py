"""P1 headroom: probe-based attribution of arm D's errors (spec v0.8 §10.5, §14 M5; researcher
decision 2026-11-25, P1-design).

    UV_PROJECT_ENVIRONMENT=.venv-models uv run python scripts/headroom_probes.py \\
        --run <arm-D run> [--run <arm-D run> ...] --config <models.yaml> --out <dir> \\
        [--manifest-dir <dir>] [--jpg-dir <dir>] [--control] [--json] \\
        [--split PILOT|TEST] [--sample N] [--sample-seed 20261130]

**Errors.** For every study of the runs and every active concept with a CheXpert label: arm D
asserts the concept when its final evidence holds it present or indeterminate (the gate's
"uncertain = asserted"); the reference names it when the study's CheXpert label is positive
or uncertain. A false finding is asserted and not named; a missed finding is named and not
asserted.

**Probes.** Each error gets k = 5 calls of the in-pipeline PROBE question (`probe:<concept>`,
the frozen template set, full image) at the PROBE temperature (0.7), each seeded from the
study hash, the concept and the probe number (B2.12). An answer is right when its polarity is
the reference's (present for a missed finding, absent for a false one), wrong when it is arm D's;
an indeterminate answer is neither; an unparsable one is unusable.

**Categories** (§10.5): indeterminate when 2 or more answers are unusable; uncertain when the
reference itself is uncertain, or the answers split; procedural when at least 4 of 5 are right;
perception when at least 4 of 5 are wrong. The headroom is the procedural share of **all**
errors, with its Wilson 95% interval, against the threshold 0.30 (spec §20 #15).

**Control** (`--control`; researcher decision 2026-11-25, P1-control): the same probes on arm
D's true positives (asserted, CheXpert label positive; uncertain labels left out). Confirmed:
present in at least 4 of 5; rejected: absent in at least 4 of 5; indeterminate with 2 or more
unusable answers; split otherwise. If fewer than half are confirmed, the probe does not
discriminate and P1 is not accepted as it stands.

The probe calls are logged to --out (outside the repository: model replies on credentialed
images). The script prints counts, shares and fixed names only: never study IDs, hashes,
replies or paths.

**TEST** (pre-registration A-0 v1.0 §9 item 7; decision 0022 amendment 2026-11-30):
`--split TEST` runs the same procedure on arm D's TEST run (and its continuations), after the
TEST run and before or after scoring: it reads only the CheXpert label file, never evaluator
scores. `--sample N` probes a seeded random sample of N errors (each error ranked by the SHA-256
of the seed, study hash, concept and kind; the N lowest, in their original order); the summary
records how many errors there were. Nothing here tunes anything.
"""

import argparse
import hashlib
import json
import math
import os
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml

from chestxpg.backends.types import DecodingParams, VLMRequest
from chestxpg.data import DataFileError, layout, load_hash_key
from chestxpg.data.hashing import HASH_KEY_FILE, file_sha256, study_hash
from chestxpg.data.outputs import MANIFEST_FILES
from chestxpg.data.readers import read_chexpert
from chestxpg.data.references import ManifestRow, read_manifest
from chestxpg.data.strata import chexpert_label_columns
from chestxpg.diagnostics import round_counts
from chestxpg.enums import Arm, Assertion, Split
from chestxpg.executor.runners import (
    PROBE_AGREEMENT,
    PROBE_TEMPERATURE,
    PROBE_TEMPLATE_PREFIX,
    TARGETED_SCHEMA,
    TARGETED_SCHEMA_ID,
    load_classifier_table,
)
from chestxpg.models import (
    BackendsConfig,
    BackendUnavailable,
    ImageStore,
    ModelConfigError,
    TemplateError,
    TemplateSet,
    build_backends,
    load_template_set,
)
from chestxpg.tracing import RunLogError, load_run
from chestxpg.vocab import Vocabulary, VocabularyError, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
FROZEN_PIN = REPO_ROOT / "config" / "templates" / "frozen.yaml"
CLASSIFIER_TABLE = REPO_ROOT / "config" / "classifier_table.yaml"
MANIFEST_DIR_VARIABLE = "CHESTXPG_MANIFEST_DIR"
JPG_DIR_VARIABLE = "CHESTXPG_JPG_DIR"
SPLITS = (Split.PILOT, Split.TEST)
DEFAULT_SAMPLE_SEED = 20261130  # pre-registration A-0 v1.0 §13
POSITIVE, UNCERTAIN_LABEL = 1.0, -1.0  # CheXpert label values (positive, uncertain)
REFERENCE_VALUES = (POSITIVE, UNCERTAIN_LABEL)
K = 5  # probes per error (§10.5)
UNUSABLE_LIMIT = 2  # this many unusable answers or more: indeterminate
THRESHOLD = 0.30  # spec §20 #15, researcher decision 2026-11-25 (P1-design)
CONTROL_THRESHOLD = 0.50  # the control's confirmation rate (P1-control)
PRESENT = frozenset({Assertion.PRESENT_DEFINITE, Assertion.PRESENT_PROBABLE})
PROBES_FILE = "headroom_probes.jsonl"


class Refused(Exception):
    pass


class Category(StrEnum):
    PROCEDURAL = "procedural"
    PERCEPTION = "perception"
    UNCERTAIN = "uncertain"
    INDETERMINATE = "indeterminate"


@dataclass(frozen=True)
class Error:
    study_hash: str
    concept: str
    kind: str  # "false_finding" or "missed_finding"
    reference: float | None  # the CheXpert label value


def polarity(answer: Assertion | None) -> str | None:
    if answer is None:
        return None
    if answer in PRESENT:
        return "present"
    return "absent" if answer is Assertion.ABSENT else "uncertain"


def classify(error: Error, answers: Sequence[Assertion | None]) -> Category:
    """§10.5 for one error and its k answers (None: unusable)."""
    if sum(a is None for a in answers) >= UNUSABLE_LIMIT:
        return Category.INDETERMINATE
    if error.reference == UNCERTAIN_LABEL:
        return Category.UNCERTAIN
    right = "present" if error.kind == "missed_finding" else "absent"
    wrong = "absent" if right == "present" else "present"
    needed = math.ceil(PROBE_AGREEMENT * len(answers))
    polarities = [polarity(a) for a in answers]
    if polarities.count(right) >= needed:
        return Category.PROCEDURAL
    if polarities.count(wrong) >= needed:
        return Category.PERCEPTION
    return Category.UNCERTAIN


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """The Wilson score interval for a proportion (95% by default)."""
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def seed(study: str, concept: str, probe: int) -> int:
    """The probe's sampling seed, from the study hash, the concept and the probe number."""
    digest = hashlib.sha256(f"{study}:{concept}:{probe}".encode()).digest()
    return int.from_bytes(digest[:4], "big")


class ControlCategory(StrEnum):
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    SPLIT = "split"
    INDETERMINATE = "indeterminate"


def classify_control(answers: Sequence[Assertion | None]) -> ControlCategory:
    """A true positive's k answers: does the probe confirm what arm D and the reference say?"""
    if sum(a is None for a in answers) >= UNUSABLE_LIMIT:
        return ControlCategory.INDETERMINATE
    needed = math.ceil(PROBE_AGREEMENT * len(answers))
    polarities = [polarity(a) for a in answers]
    if polarities.count("present") >= needed:
        return ControlCategory.CONFIRMED
    if polarities.count("absent") >= needed:
        return ControlCategory.REJECTED
    return ControlCategory.SPLIT


def find_true_positives(
    asserted: dict[str, frozenset[str]],
    labels: dict[str, dict[str, float | None]],
    vocabulary: Vocabulary,
) -> list[Error]:
    """Arm D's assertions that the reference labels positive (kind "true_positive")."""
    found = []
    for study in sorted(asserted):
        for concept in vocabulary.active_concept_ids():
            label = vocabulary.concept(concept).chexpert_label
            if label and concept in asserted[study] and labels[study].get(label) == POSITIVE:
                found.append(Error(study, concept, "true_positive", POSITIVE))
    return found


def find_errors(
    asserted: dict[str, frozenset[str]],
    labels: dict[str, dict[str, float | None]],
    vocabulary: Vocabulary,
) -> list[Error]:
    """The errors of every study (by hash) against its CheXpert labels, in a fixed order."""
    errors = []
    for study in sorted(asserted):
        for concept in vocabulary.active_concept_ids():
            label = vocabulary.concept(concept).chexpert_label
            if not label:
                continue
            value = labels[study].get(label)
            named = value in REFERENCE_VALUES
            said = concept in asserted[study]
            if said and not named:
                errors.append(Error(study, concept, "false_finding", value))
            elif named and not said:
                errors.append(Error(study, concept, "missed_finding", value))
    return errors


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="P1 headroom: probe attribution (§10.5).")
    parser.add_argument("--run", type=Path, action="append", required=True, help="an arm-D run")
    parser.add_argument("--config", type=Path, required=True, help="the models configuration")
    parser.add_argument("--out", type=Path, required=True, help="where the probe log goes")
    parser.add_argument("--manifest-dir", type=Path, help=f"default: ${MANIFEST_DIR_VARIABLE}")
    parser.add_argument("--jpg-dir", type=Path, help=f"default: ${JPG_DIR_VARIABLE}")
    parser.add_argument(
        "--control", action="store_true", help="probe arm D's true positives instead"
    )
    parser.add_argument("--json", action="store_true", help="print the counts as JSON")
    parser.add_argument("--split", default="PILOT", help="PILOT (default) or TEST")
    parser.add_argument("--sample", type=int, help="probe a seeded random sample of N errors")
    parser.add_argument("--sample-seed", type=int, default=DEFAULT_SAMPLE_SEED)
    return parser


def sample_errors(errors: Sequence["Error"], size: int, sample_seed: int) -> list["Error"]:
    """The `size` errors with the lowest SHA-256 of (seed, study, concept, kind), in their
    original order; all of them when there are no more than `size`."""
    if size >= len(errors):
        return list(errors)

    def rank(error: "Error") -> str:
        key = f"{sample_seed}|{error.study_hash}|{error.concept}|{error.kind}"
        return hashlib.sha256(key.encode()).hexdigest()

    chosen = set(sorted(range(len(errors)), key=lambda i: rank(errors[i]))[:size])
    return [e for i, e in enumerate(errors) if i in chosen]


def _model_backends(
    config: BackendsConfig, templates: TemplateSet, images: ImageStore, vocabulary: Vocabulary
) -> Any:
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    return build_backends(config, templates, images, vocabulary, classifier_table=table)


BACKEND_FACTORY: Callable[[BackendsConfig, TemplateSet, ImageStore, Vocabulary], Any] = (
    _model_backends
)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        summary = _summary(args)
    except Refused as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (
        DataFileError, RunLogError, VocabularyError, ModelConfigError, TemplateError,
        BackendUnavailable, ValueError,
    ) as error:  # fmt: skip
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


def _frozen_templates() -> TemplateSet:
    pin = yaml.safe_load(FROZEN_PIN.read_text(encoding="utf-8"))
    templates = load_template_set(FROZEN_PIN.parent / pin["set"])
    if templates.sha256 != pin["sha256"]:
        raise Refused("the frozen template set has changed: its hash is not the pin's")
    return templates


def _summary(args: argparse.Namespace) -> dict[str, Any]:
    out = args.out.resolve()
    if out.is_relative_to(REPO_ROOT.resolve()):
        raise Refused("--out is inside the repository: give a directory outside it")
    if out.exists() and any(out.iterdir()):
        raise Refused("--out is not empty")
    manifest_dir = _directory(args.manifest_dir, "--manifest-dir", MANIFEST_DIR_VARIABLE)
    jpg_dir = _directory(args.jpg_dir, "--jpg-dir", JPG_DIR_VARIABLE)
    hash_key = load_hash_key(os.environ, REPO_ROOT / HASH_KEY_FILE)
    vocabulary = load_vocabulary(DEFAULT_VOCABULARY)

    try:
        split = Split(args.split.upper())
    except ValueError:
        raise Refused("--split: PILOT or TEST") from None
    if split not in SPLITS:
        raise Refused("--split: PILOT or TEST")
    if args.sample is not None and args.sample < 1:
        raise Refused("--sample: at least 1")
    manifest = manifest_dir / MANIFEST_FILES[split.value.lower()]
    rows = read_manifest(manifest)
    for line, row in enumerate(rows, start=2):
        if study_hash(row.study_id, hash_key) != row.study_hash:
            raise Refused(f"{manifest.name}: line {line}: the study hash does not match the key")
    by_hash: dict[str, ManifestRow] = {row.study_hash: row for row in rows}

    asserted: dict[str, frozenset[str]] = {}
    for run_dir in args.run:
        try:
            run = load_run(run_dir)
        except RunLogError:
            raise Refused("--run: not the logs of a graph run") from None
        if run.manifest.arm is not Arm.D or run.manifest.split is not split:
            raise Refused(f"--run: an arm-D run on {split.value}")
        # copy_at only affects the list-copying count, not used here
        for study, counts in round_counts(run, vocabulary, copy_at=3).studies.items():
            if study in asserted:
                raise Refused("a study is in two of the runs")
            asserted[study] = counts.present | counts.indeterminate
    if set(asserted) - set(by_hash):
        raise Refused(f"a study of the runs is not in {manifest.name}")

    columns = sorted(chexpert_label_columns(vocabulary))
    chexpert = {
        r.study_id: r.labels for r in read_chexpert(jpg_dir / layout.CHEXPERT_FILE, columns)
    }
    if any(by_hash[s].study_id not in chexpert for s in asserted):
        raise DataFileError(f"a study of the runs has no row in {layout.CHEXPERT_FILE}")
    labels = {s: chexpert[by_hash[s].study_id] for s in asserted}
    found = (find_true_positives if args.control else find_errors)(asserted, labels, vocabulary)
    errors = found if args.sample is None else sample_errors(found, args.sample, args.sample_seed)

    files = {s: jpg_dir / by_hash[s].image_path for s in {e.study_hash for e in errors}}
    if any(not f.is_file() for f in files.values()):
        raise Refused("an image of a study with an error is missing")
    images = ImageStore.from_files(files.values()) if files else None
    refs = {s: file_sha256(f) for s, f in files.items()}
    backends = (
        BACKEND_FACTORY(
            BackendsConfig.from_file(args.config), _frozen_templates(), images, vocabulary
        )
        if images is not None
        else None
    )

    out.mkdir(parents=True, exist_ok=True)
    answered: list[tuple[Error, list[Assertion | None]]] = []
    with (out / PROBES_FILE).open("w", encoding="utf-8") as log:
        for error in errors:
            answered.append((error, _probe(backends, error, refs[error.study_hash], log)))
    sampling = {
        "split": split.value,
        "found": len(found),
        "sample": args.sample,
        "sample_seed": args.sample_seed if args.sample is not None else None,
    }
    if args.control:
        summary = _control_counts([(e, classify_control(a)) for e, a in answered], len(asserted))
    else:
        summary = _counts([(e, classify(e, a)) for e, a in answered], len(asserted))
    return {**summary, "sampling": sampling}


def _probe(backends: Any, error: Error, image_ref: str, log: Any) -> list[Assertion | None]:
    answers: list[Assertion | None] = []
    for n in range(1, K + 1):
        request = VLMRequest(
            call_id=f"{error.study_hash[:12]}-p1-{error.concept}-{n}",
            template_id=PROBE_TEMPLATE_PREFIX + error.concept,
            image_ref=image_ref,
            finding_concepts=[error.concept],
            output_schema_id=TARGETED_SCHEMA_ID,
            output_schema=TARGETED_SCHEMA,
            decoding=DecodingParams(
                temperature=PROBE_TEMPERATURE, seed=seed(error.study_hash, error.concept, n)
            ),
        )
        try:
            response = backends.vlm.query(request)
        except Exception:  # a failed call is an unusable answer
            answers.append(None)
            log.write(json.dumps({"call_id": request.call_id, "status": "error"}) + "\n")
            continue
        parsed = response.parsed
        value = parsed.get("assertion") if isinstance(parsed, dict) else None
        answer = Assertion(value) if value in {a.value for a in Assertion} else None
        answers.append(answer)
        log.write(
            json.dumps(
                {
                    "call_id": request.call_id,
                    "study_hash": error.study_hash,
                    "concept": error.concept,
                    "kind": error.kind,
                    "probe": n,
                    "seed": request.decoding.seed,
                    "raw_output": response.raw_output,
                    "answer": answer.value if answer else None,
                    "model_revision": response.meta.model_revision,
                    "template_hash": response.meta.template_hash,
                }
            )
            + "\n"
        )
    return answers


def _counts(categories: list[tuple[Error, Category]], studies: int) -> dict[str, Any]:
    total = len(categories)
    overall = Counter(c.value for _, c in categories)
    procedural = overall[Category.PROCEDURAL.value]
    low, high = wilson(procedural, total)
    share = procedural / total if total else 0.0
    if low >= THRESHOLD:
        verdict = "above"
    elif high < THRESHOLD:
        verdict = "below"
    else:
        verdict = "spans"
    by_kind: dict[str, Counter[str]] = {}
    by_concept: dict[str, Counter[str]] = {}
    for error, category in categories:
        by_kind.setdefault(error.kind, Counter())[category.value] += 1
        by_concept.setdefault(error.concept, Counter())[category.value] += 1
    return {
        "studies": studies,
        "errors": total,
        "probes_per_error": K,
        "categories": {c.value: overall[c.value] for c in Category},
        "procedural_share": share,
        "wilson_95": [low, high],
        "threshold": THRESHOLD,
        "threshold_verdict": verdict,
        "by_kind": {k: {c.value: v[c.value] for c in Category} for k, v in sorted(by_kind.items())},
        "by_concept": {
            k: {c.value: v[c.value] for c in Category} for k, v in sorted(by_concept.items())
        },
    }


def _control_counts(
    categories: list[tuple[Error, ControlCategory]], studies: int
) -> dict[str, Any]:
    total = len(categories)
    overall = Counter(c.value for _, c in categories)
    confirmed = overall[ControlCategory.CONFIRMED.value]
    low, high = wilson(confirmed, total)
    rate = confirmed / total if total else 0.0
    by_concept: dict[str, Counter[str]] = {}
    for error, category in categories:
        by_concept.setdefault(error.concept, Counter())[category.value] += 1
    return {
        "control": True,
        "studies": studies,
        "true_positives": total,
        "probes_per_error": K,
        "categories": {c.value: overall[c.value] for c in ControlCategory},
        "confirmation_rate": rate,
        "wilson_95": [low, high],
        "control_threshold": CONTROL_THRESHOLD,
        "discriminates": rate >= CONTROL_THRESHOLD,
        "by_concept": {
            k: {c.value: v[c.value] for c in ControlCategory} for k, v in sorted(by_concept.items())
        },
    }


def _control_text(summary: dict[str, Any]) -> str:
    low, high = summary["wilson_95"]
    names = [c.value for c in ControlCategory]
    verdict = "at or above" if summary["discriminates"] else "below"
    lines = [
        f"P1 control: {summary['studies']} studies, {summary['true_positives']} true positives, "
        f"{summary['probes_per_error']} probes each",
        "",
        "categories: " + ", ".join(f"{n} {summary['categories'][n]}" for n in names),
        f"confirmation rate {summary['confirmation_rate']:.3f} (Wilson 95% {low:.3f}-{high:.3f}); "
        f"{verdict} the {summary['control_threshold']:.2f} rule",
        "",
        f"{'by':24} " + " ".join(f"{n:>13}" for n in names),
    ]
    for key, counts in summary["by_concept"].items():
        lines.append(f"{key:24} " + " ".join(f"{counts[n]:>13}" for n in names))
    return "\n".join(lines)


def _text(summary: dict[str, Any]) -> str:
    if summary.get("control"):
        return _control_text(summary)
    low, high = summary["wilson_95"]
    names = [c.value for c in Category]
    lines = [
        f"P1 headroom: {summary['studies']} studies, {summary['errors']} errors, "
        f"{summary['probes_per_error']} probes each",
        "",
        "categories: " + ", ".join(f"{n} {summary['categories'][n]}" for n in names),
        f"procedural share {summary['procedural_share']:.3f} (Wilson 95% {low:.3f}-{high:.3f}); "
        f"threshold {summary['threshold']:.2f}: the interval is {summary['threshold_verdict']} it",
        "",
        f"{'by':24} " + " ".join(f"{n:>13}" for n in names),
    ]
    for group in ("by_kind", "by_concept"):
        for key, counts in summary[group].items():
            lines.append(f"{key:24} " + " ".join(f"{counts[n]:>13}" for n in names))
        lines.append("")
    return "\n".join(lines).rstrip()


if __name__ == "__main__":
    sys.exit(main())
