"""The lexicon round-trip test (spec v0.8 §4.5 "Round-trip test (M2b)", D14; V7-11): every
phrase of both lexicons, rendered for every active concept, read by CheXbert.

    UV_PROJECT_ENVIRONMENT=.venv-evaluators uv run python scripts/lexicon_round_trip.py \\
        --chexbert-checkpoint <chexbert.pth> --chexbert-revision <rev> --chexbert-sha256 <sha> \\
        --chexbert-bert-dir <dir> --chexbert-bert-revision <rev> --chexbert-bert-sha256 <sha> \\
        [--radgraph-checkpoint <model.tar.gz> --radgraph-revision <rev> --radgraph-sha256 <sha> \\
         --radgraph-bert-dir <dir> --radgraph-bert-revision <rev> --radgraph-bert-sha256 <sha>] \\
        [--second config/lexicon_second.yaml] [--json]

For each lexicon (the vocabulary's, then the second) and each active concept it renders, with
the report writer's own functions: present_definite, present_probable and indeterminate without
a side, and with the concept's first side and zone where it has them; absent; and the sided
negative where the lexicon has one and the concept a side. CheXbert labels every sentence; the
concept's label must take a value the vocabulary's `lexicon.round_trip_test.expected` allows
for the phrase. Labels the sentence sets besides it are listed.

With the RadGraph files given (decision 0015, amendment 2026-11-24), RadGraph annotates every
sentence too: the observation entities (OBS-*) on the words of the concept's display name must
all carry a label the expected `radgraph_entity` names. Without them RadGraph is not run. The
sentences are the project's own phrases, so no MIMIC data is read;
the script prints the full table. It never changes a phrase: a mismatch is revised by the
researchers before the freeze, or recorded as a limitation (on_mismatch).
"""

import argparse
import json
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from chestxpg.enums import Assertion, Side, Zone
from chestxpg.evaluation import (
    BERT_BASE_UNCASED_SOURCE,
    CHEXBERT_SOURCE,
    PUBMEDBERT_SOURCE,
    RADGRAPH_SOURCE,
    CheckpointPin,
    CheXbertHeads,
    CheXbertLabeler,
    EvaluationError,
    LabelTables,
    LabelValue,
    load_chexbert_model,
    load_radgraph_model,
    parse_annotation,
    verify_checkpoint,
)
from chestxpg.executor.runners import render_finding, render_negative
from chestxpg.vocab import Vocabulary, VocabularyError, load_lexicon, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
DEFAULT_SECOND = REPO_ROOT / "config" / "lexicon_second.yaml"
DEFAULT_CHEXBERT_CONFIG = REPO_ROOT / "config" / "chexbert.yaml"
ABSENT_SIDED = "absent_sided"
# as the writer: these sides are written as words, these zones leave the zone phrase out
SIDE_WORDS = (Side.RIGHT, Side.LEFT, Side.BILATERAL)
NO_ZONE = (Zone.NA, Zone.DIFFUSE)
NOT_RUN = "not run (no RadGraph files given)"
_OBSERVATION = re.compile(r"OBS-(?:DP|DA|U)")

CHEXBERT_LOADER: Callable[..., Any] = load_chexbert_model
RADGRAPH_LOADER: Callable[..., Any] = load_radgraph_model
RADGRAPH_FLAGS = (
    "radgraph_checkpoint",
    "radgraph_revision",
    "radgraph_sha256",
    "radgraph_bert_dir",
    "radgraph_bert_revision",
    "radgraph_bert_sha256",
)


class Refused(Exception):
    pass


@dataclass(frozen=True)
class Case:
    lexicon: str
    concept: str
    phrase: str  # an assertion value, or absent_sided
    side: str
    zone: str
    sentence: str
    label: str  # the concept's CheXbert label


@dataclass(frozen=True)
class Result:
    lexicon: str
    concept: str
    phrase: str
    side: str
    zone: str
    sentence: str
    label: str
    value: str
    expected: list[str]
    matches: bool
    others: dict[str, str]


def _clean(text: str) -> str:
    """As the writer cleans a rendered sentence: spaces collapsed, first letter capital."""
    text = re.sub(r"\s+", " ", text).strip()
    return text[:1].upper() + text[1:]


def _side(vocabulary: Vocabulary, concept: str) -> Side | None:
    region = vocabulary.concept(concept).owner_region
    if region is None:
        return None
    allowed = vocabulary.allowed_sides(region, concept)
    return next((s for s in SIDE_WORDS if s.value in allowed), None)


def _zone(vocabulary: Vocabulary, concept: str) -> Zone | None:
    try:
        zones = vocabulary.allowed_zones(concept)
    except ValueError:
        return None
    return next((Zone(z) for z in zones if Zone(z) not in NO_ZONE), None)


def sided_phrase(path: Path) -> str | None:
    """The `lexicon.absent_sided.phrase` of a vocabulary or lexicon file, read from the file
    itself: the vocabulary does not expose it, so the writer cannot use it (R3w; V13). The
    loaders have checked its placeholders."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    sided = (data.get("lexicon") or {}).get(ABSENT_SIDED)
    return str(sided["phrase"]) if isinstance(sided, dict) and "phrase" in sided else None


def cases(vocabulary: Vocabulary, name: str, absent_sided: str | None = None) -> list[Case]:
    """Every sentence of one lexicon (`vocabulary.lexicon()`, and its sided negative
    `absent_sided`) for every active concept that has a CheXbert label."""
    out: list[Case] = []
    for concept in vocabulary.active_concept_ids():
        label = vocabulary.concept(concept).chexpert_label
        if not label:
            continue
        side, zone = _side(vocabulary, concept), _zone(vocabulary, concept)
        variants: list[tuple[Side, Zone]] = [(Side.NA, Zone.NA)]
        if side is not None:
            variants.append((side, Zone.NA))
        if zone is not None:
            variants.append((side or Side.NA, zone))
        for assertion in (
            Assertion.PRESENT_DEFINITE,
            Assertion.PRESENT_PROBABLE,
            Assertion.INDETERMINATE,
        ):
            for s, z in variants:
                sentence = render_finding(vocabulary, concept, assertion, s, z)
                out.append(Case(name, concept, assertion.value, s.value, z.value, sentence, label))
        negative = render_negative(vocabulary, concept)
        out.append(Case(name, concept, Assertion.ABSENT.value, "n/a", "n/a", negative, label))
        if absent_sided and side is not None:
            display = vocabulary.concept(concept).display or concept
            sided = _clean(absent_sided.format(side_adj=side.value, display=display))
            out.append(Case(name, concept, ABSENT_SIDED, side.value, "n/a", sided, label))
    # a device's definite sentence has no side: keep one of the identical sentences
    unique: dict[tuple[str, str, str, str], Case] = {}
    for case in out:
        unique.setdefault((case.concept, case.phrase, case.sentence, case.lexicon), case)
    return list(unique.values())


def expected_values(vocabulary_path: Path) -> dict[str, list[str]]:
    """Per phrase, the CheXbert values `lexicon.round_trip_test.expected` allows: the label
    values its text names ("positive or uncertain (INV)" allows both)."""
    data = yaml.safe_load(vocabulary_path.read_text(encoding="utf-8"))
    expected = data["lexicon"]["round_trip_test"]["expected"]
    names = [v.value for v in LabelValue if v is not LabelValue.BLANK]
    allowed: dict[str, list[str]] = {}
    for phrase, entry in expected.items():
        words = set(re.findall(r"[a-z]+", str(entry["chexbert"]).lower()))
        allowed[phrase] = [n for n in names if n in words]
        if not allowed[phrase]:
            raise ValueError(f"round_trip_test.expected.{phrase}: names no CheXbert value")
    return allowed


@dataclass(frozen=True)
class GraphResult:
    lexicon: str
    concept: str
    phrase: str
    sentence: str
    labels: list[str]  # observation labels on the display's words, sorted
    expected: list[str]
    matches: bool


def radgraph_expected(vocabulary_path: Path) -> dict[str, list[str]]:
    """Per phrase, the observation labels `lexicon.round_trip_test.expected` allows
    ("OBS-DP or OBS-U (INV)" allows both)."""
    data = yaml.safe_load(vocabulary_path.read_text(encoding="utf-8"))
    expected = data["lexicon"]["round_trip_test"]["expected"]
    allowed: dict[str, list[str]] = {}
    for phrase, entry in expected.items():
        allowed[phrase] = sorted(set(_OBSERVATION.findall(str(entry["radgraph_entity"]))))
        if not allowed[phrase]:
            raise ValueError(f"round_trip_test.expected.{phrase}: names no RadGraph label")
    return allowed


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


def judge_graphs(
    vocabulary: Vocabulary,
    all_cases: Sequence[Case],
    annotations: Sequence[Any],
    expected: dict[str, list[str]],
) -> list[GraphResult]:
    """An observation entity counts when its tokens are words of the concept's display name;
    a sentence matches when it has one and every such label is expected."""
    results = []
    for case, raw in zip(all_cases, annotations, strict=True):
        display = _words(vocabulary.concept(case.concept).display or case.concept)
        labels = sorted(
            {
                e.label
                for e in parse_annotation(raw).entities
                if e.label.startswith("OBS") and _words(e.tokens) and _words(e.tokens) <= display
            }
        )
        allowed = expected[case.phrase]
        results.append(
            GraphResult(case.lexicon, case.concept, case.phrase, case.sentence, labels, allowed,
                        bool(labels) and set(labels) <= set(allowed))
        )  # fmt: skip
    return results


def judge(
    all_cases: Sequence[Case],
    labels: Sequence[dict[str, LabelValue]],
    expected: dict[str, list[str]],
) -> list[Result]:
    results = []
    for case, values in zip(all_cases, labels, strict=True):
        value = values[case.label].value
        others = {
            k: v.value for k, v in values.items() if k != case.label and v is not LabelValue.BLANK
        }
        allowed = expected[case.phrase]
        results.append(
            Result(**asdict(case), value=value, expected=allowed, matches=value in allowed,
                   others=others)
        )  # fmt: skip
    return results


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The lexicon round-trip test (D14).")
    parser.add_argument("--vocab", type=Path, default=DEFAULT_VOCABULARY)
    parser.add_argument("--second", type=Path, default=DEFAULT_SECOND, help="the second lexicon")
    parser.add_argument("--chexbert-config", type=Path, default=DEFAULT_CHEXBERT_CONFIG)
    parser.add_argument("--chexbert-checkpoint", type=Path, required=True)
    parser.add_argument("--chexbert-revision", required=True)
    parser.add_argument("--chexbert-sha256", required=True)
    parser.add_argument("--chexbert-bert-dir", type=Path, required=True)
    parser.add_argument("--chexbert-bert-revision", required=True)
    parser.add_argument("--chexbert-bert-sha256", required=True)
    for flag in RADGRAPH_FLAGS:
        kind = Path if flag in ("radgraph_checkpoint", "radgraph_bert_dir") else str
        parser.add_argument("--" + flag.replace("_", "-"), type=kind)
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        summary = _summary(args)
    except Refused as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (EvaluationError, VocabularyError, ValueError, KeyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2) if args.json else _text(summary))
    return 0


def _labeler(args: argparse.Namespace, vocabulary: Vocabulary) -> CheXbertLabeler:
    try:
        pin = CheckpointPin(
            source=CHEXBERT_SOURCE, revision=args.chexbert_revision, sha256=args.chexbert_sha256
        )
        bert_pin = CheckpointPin(
            source=BERT_BASE_UNCASED_SOURCE,
            revision=args.chexbert_bert_revision,
            sha256=args.chexbert_bert_sha256,
        )
    except ValidationError:
        raise Refused(
            "each --...-sha256 is 64 lowercase hex digits, each revision non-empty"
        ) from None
    verify_checkpoint(args.chexbert_checkpoint, pin)
    verify_checkpoint(args.chexbert_bert_dir, bert_pin)
    tables = LabelTables.from_vocabulary(vocabulary)
    heads = CheXbertHeads.from_file(args.chexbert_config, tables)
    model = CHEXBERT_LOADER(args.chexbert_checkpoint, bert_dir=args.chexbert_bert_dir, heads=heads)
    return CheXbertLabeler(
        model, tables, checkpoint=pin, auxiliary=(bert_pin,), config_sha256=heads.sha256
    )


def _pin(source: Any, revision: str, sha256: str) -> CheckpointPin:
    try:
        return CheckpointPin(source=source, revision=revision, sha256=sha256)
    except ValidationError:
        raise Refused(
            "each --...-sha256 is 64 lowercase hex digits, each revision non-empty"
        ) from None


def _radgraph(args: argparse.Namespace) -> tuple[Any, list[dict[str, Any]]] | None:
    """The RadGraph model and its pins, when its files are given (all six flags or none)."""
    given = [f for f in RADGRAPH_FLAGS if getattr(args, f) is not None]
    if not given:
        return None
    if len(given) != len(RADGRAPH_FLAGS):
        missing = [f for f in RADGRAPH_FLAGS if f not in given]
        raise Refused("RadGraph needs " + ", ".join("--" + f.replace("_", "-") for f in missing))
    pin = _pin(RADGRAPH_SOURCE, args.radgraph_revision, args.radgraph_sha256)
    bert_pin = _pin(PUBMEDBERT_SOURCE, args.radgraph_bert_revision, args.radgraph_bert_sha256)
    verify_checkpoint(args.radgraph_checkpoint, pin)
    verify_checkpoint(args.radgraph_bert_dir, bert_pin)
    model = RADGRAPH_LOADER(args.radgraph_checkpoint, bert_dir=args.radgraph_bert_dir)
    return model, [pin.model_dump(mode="json"), bert_pin.model_dump(mode="json")]


def _summary(args: argparse.Namespace) -> dict[str, Any]:
    vocabulary = load_vocabulary(args.vocab)
    second = load_lexicon(args.second)
    expected = expected_values(args.vocab)
    all_cases = [
        *cases(vocabulary, "first", sided_phrase(args.vocab)),
        *cases(vocabulary.with_lexicon(second), "second", sided_phrase(args.second)),
    ]
    labeler = _labeler(args, vocabulary)
    radgraph = _radgraph(args)
    results = judge(all_cases, labeler.label([c.sentence for c in all_cases]), expected)
    graph: dict[str, Any] | None = None
    if radgraph is not None:
        model, pins = radgraph
        graph_expected = radgraph_expected(args.vocab)
        annotations = model.annotate([c.sentence for c in all_cases])
        graph_results = judge_graphs(vocabulary, all_cases, annotations, graph_expected)
        graph = {
            "model": model.description.model_dump(mode="json"),
            "pins": pins,
            "expected": graph_expected,
            "by_phrase": _counts(graph_results),
            "results": [asdict(r) for r in graph_results],
        }
    return {
        "vocabulary_sha256": vocabulary.sha256,
        "second_lexicon": args.second.name,
        "chexbert": labeler.description.model_dump(mode="json"),
        "radgraph": graph if graph is not None else NOT_RUN,
        "expected": expected,
        "by_phrase": _counts(results),
        "results": [asdict(r) for r in results],
    }


def _counts(results: Sequence[Result | GraphResult]) -> dict[str, dict[str, dict[str, int]]]:
    by_phrase: dict[str, dict[str, dict[str, int]]] = {}
    for r in results:
        counts = by_phrase.setdefault(r.lexicon, {}).setdefault(
            r.phrase, {"sentences": 0, "matching": 0}
        )
        counts["sentences"] += 1
        counts["matching"] += r.matches
    return by_phrase


def _graph_text(graph: dict[str, Any]) -> list[str]:
    lines = [
        "",
        "RadGraph: matching per lexicon and phrase (observation labels on the display's words "
        "all expected):",
    ]
    for lexicon, phrases in graph["by_phrase"].items():
        for phrase, c in phrases.items():
            allowed = "/".join(graph["expected"][phrase])
            lines.append(
                f"  {lexicon:7} {phrase:17} {c['matching']:>3} of {c['sentences']:<3} "
                f"(expected {allowed})"
            )
    lines += ["", "RadGraph mismatches:"]
    mismatches = [r for r in graph["results"] if not r["matches"]]
    for r in mismatches:
        labels = "/".join(r["labels"]) or "none"
        lines.append(
            f"  {r['lexicon']:7} {r['concept']:28} {r['phrase']:17} {labels:13} {r['sentence']!r}"
        )
    if not mismatches:
        lines.append("  (none)")
    return lines


def _text(summary: dict[str, Any]) -> str:
    graph = summary["radgraph"]
    ran = isinstance(graph, dict)
    lines = [
        f"lexicon round trip: {len(summary['results'])} sentences; CheXbert; RadGraph "
        f"{'run' if ran else graph}",
        "",
        "matching per lexicon and phrase (CheXbert value of the concept's label in the "
        "expected set):",
    ]
    for lexicon, phrases in summary["by_phrase"].items():
        for phrase, c in phrases.items():
            allowed = "/".join(summary["expected"][phrase])
            lines.append(
                f"  {lexicon:7} {phrase:17} {c['matching']:>3} of {c['sentences']:<3} "
                f"(expected {allowed})"
            )
    lines += ["", "mismatches:"]
    mismatches = [r for r in summary["results"] if not r["matches"]]
    for r in mismatches:
        lines.append(
            f"  {r['lexicon']:7} {r['concept']:28} {r['phrase']:17} {r['value']:10} "
            f"{r['sentence']!r}"
        )
    if not mismatches:
        lines.append("  (none)")
    lines += ["", "other labels set (sentence -> label: value):"]
    others = [r for r in summary["results"] if r["others"]]
    for r in others:
        labels = ", ".join(f"{k}: {v}" for k, v in sorted(r["others"].items()))
        lines.append(f"  {r['lexicon']:7} {r['sentence']!r} -> {labels}")
    if not others:
        lines.append("  (none)")
    if ran:
        lines += _graph_text(graph)
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
