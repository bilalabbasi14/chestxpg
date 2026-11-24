"""The vocabulary frequency audit on PILOT + POOL references (spec v0.8 §8 "Vocabulary frequency
audit (D9)"; vocabulary open item V7; researcher decision 2026-11-24, M2b-audit).

    uv run python scripts/frequency_audit.py --manifest-dir <dir> --jpg-dir <dir> \\
        --reports-dir <dir> [--json]

For the studies of the PILOT and POOL manifests (never CONFIRM or TEST) it counts:

- per candidate concept, the studies whose Findings section mentions one of its terms
  (`config/frequency_audit_terms.yaml`) without negation, and the studies that mention it only
  negated. A mention is a term as whole words; it is negated when a vocabulary negation cue
  comes earlier in the same sentence;
- per active concept with a CheXpert label, the studies whose label is positive or uncertain.

A candidate mentioned in at least 10% of the studies is marked for the researchers (activation
needs their approval, D9); the audit itself activates nothing. Every manifest row's study hash
is checked against the key (CHESTXPG_HASH_KEY or the git-ignored file .chestxpg-hash-key)
before any report or label is read. It prints counts and fixed names only (concept IDs, split
names): never study IDs, hashes, report text or paths.
"""

import argparse
import json
import os
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from chestxpg.data import DataFileError, layout, load_hash_key
from chestxpg.data.findings import FindingsStatus, extract_findings
from chestxpg.data.hashing import HASH_KEY_FILE, study_hash
from chestxpg.data.outputs import MANIFEST_FILES
from chestxpg.data.readers import read_chexpert, read_report
from chestxpg.data.references import ManifestRow, read_manifest
from chestxpg.data.strata import chexpert_label_columns
from chestxpg.enums import ConceptStatus
from chestxpg.vocab import Vocabulary, VocabularyError, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v0.3.yaml"
DEFAULT_TERMS = REPO_ROOT / "config" / "frequency_audit_terms.yaml"
MANIFEST_DIR_VARIABLE = "CHESTXPG_MANIFEST_DIR"
JPG_DIR_VARIABLE = "CHESTXPG_JPG_DIR"
REPORTS_DIR_VARIABLE = "CHESTXPG_REPORTS_DIR"
# the audit's splits (spec v0.8 §8: PILOT + POOL references only)
SPLITS = ("pilot", "pool")
# a positive or uncertain CheXpert label names the finding (as the pilot counts, O2)
REFERENCE_VALUES = (1.0, -1.0)
# a candidate mentioned in this share of the studies goes to the researchers (M2b-audit)
ATTENTION_SHARE = 0.10
_SENTENCE_END = re.compile(r"[.;!?]")


class Refused(Exception):
    pass


class TermsError(ValueError):
    pass


def load_terms(path: Path, vocabulary: Vocabulary) -> dict[str, list[str]]:
    """The term lists: exactly the vocabulary's candidate concepts, each a non-empty list of
    non-empty lower-case strings."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        raise TermsError(f"{path.name}: not valid YAML") from None
    if not isinstance(data, dict) or set(data) != {"terms"} or not isinstance(data["terms"], dict):
        raise TermsError(f"{path.name}: needs exactly the key 'terms', a mapping")
    candidates = {
        c
        for c in vocabulary.concept_ids()
        if vocabulary.concept(c).status == ConceptStatus.CANDIDATE
    }
    given = set(data["terms"])
    if given != candidates:
        raise TermsError(
            f"{path.name}: terms must list exactly the candidate concepts; "
            f"missing {sorted(candidates - given)}, unknown {sorted(given - candidates)}"
        )
    terms: dict[str, list[str]] = {}
    for concept, values in data["terms"].items():
        if (
            not isinstance(values, list)
            or not values
            or not all(isinstance(v, str) and v.strip() for v in values)
        ):
            raise TermsError(f"{path.name}: {concept}: needs a non-empty list of terms")
        if any(v != v.lower() for v in values):
            raise TermsError(f"{path.name}: {concept}: terms are lower case")
        terms[concept] = [" ".join(v.split()) for v in values]
    return terms


def _pattern(phrases: Iterable[str]) -> re.Pattern[str]:
    alternatives = sorted({re.escape(p).replace(r"\ ", r"\s+") for p in phrases}, key=len)
    return re.compile(r"\b(?:" + "|".join(reversed(alternatives)) + r")\b")


@dataclass
class Matcher:
    """Mentions of each candidate in a text, split into sentences, negated or not."""

    terms: Mapping[str, Sequence[str]]
    negation_cues: Sequence[str]
    _terms: dict[str, re.Pattern[str]] = field(init=False)
    _cues: re.Pattern[str] = field(init=False)

    def __post_init__(self) -> None:
        self._terms = {c: _pattern(t) for c, t in self.terms.items()}
        self._cues = _pattern(cue.lower() for cue in self.negation_cues)

    def mentions(self, text: str) -> dict[str, bool]:
        """Per mentioned candidate: True if one mention is not negated, False if all are."""
        found: dict[str, bool] = {}
        for sentence in _SENTENCE_END.split(" ".join(text.lower().split())):
            for concept, pattern in self._terms.items():
                for match in pattern.finditer(sentence):
                    negated = self._cues.search(sentence, 0, match.start()) is not None
                    found[concept] = found.get(concept, False) or not negated
        return found


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The vocabulary frequency audit (D9).")
    parser.add_argument(
        "--manifest-dir", type=Path, help=f"the split manifests; default: ${MANIFEST_DIR_VARIABLE}"
    )
    parser.add_argument(
        "--jpg-dir", type=Path, help=f"holds the CheXpert label file; default: ${JPG_DIR_VARIABLE}"
    )
    parser.add_argument(
        "--reports-dir",
        type=Path,
        help=f"holds the reports under files/; default: ${REPORTS_DIR_VARIABLE}",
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
    except (DataFileError, TermsError, VocabularyError, ValueError) as error:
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


def _rows(manifest_dir: Path, hash_key: bytes) -> dict[str, list[ManifestRow]]:
    rows: dict[str, list[ManifestRow]] = {}
    for split in SPLITS:
        path = manifest_dir / MANIFEST_FILES[split]
        rows[split] = read_manifest(path)
        for line, row in enumerate(rows[split], start=2):
            if study_hash(row.study_id, hash_key) != row.study_hash:
                raise Refused(f"{path.name}: line {line}: the study hash does not match the key")
    return rows


def _summary(args: argparse.Namespace) -> dict[str, Any]:
    manifest_dir = _directory(args.manifest_dir, "--manifest-dir", MANIFEST_DIR_VARIABLE)
    jpg_dir = _directory(args.jpg_dir, "--jpg-dir", JPG_DIR_VARIABLE)
    reports_dir = _directory(args.reports_dir, "--reports-dir", REPORTS_DIR_VARIABLE)
    hash_key = load_hash_key(os.environ, REPO_ROOT / HASH_KEY_FILE)
    vocabulary = load_vocabulary(DEFAULT_VOCABULARY)
    terms = load_terms(DEFAULT_TERMS, vocabulary)
    matcher = Matcher(terms, vocabulary.negation_cues())
    rows = _rows(manifest_dir, hash_key)

    columns = sorted(chexpert_label_columns(vocabulary))
    labels = {r.study_id: r.labels for r in read_chexpert(jpg_dir / layout.CHEXPERT_FILE, columns)}
    active = {
        c: label
        for c in vocabulary.active_concept_ids()
        if (label := vocabulary.concept(c).chexpert_label)
    }

    per_split: dict[str, dict[str, Any]] = {}
    for split, split_rows in rows.items():
        mentioned = dict.fromkeys(terms, 0)
        negated_only = dict.fromkeys(terms, 0)
        reference = dict.fromkeys(active, 0)
        unread = 0
        for row in split_rows:
            report = read_report(reports_dir, row.subject_id, row.study_id, hash_key)
            findings = extract_findings(report.text) if report is not None else None
            if findings is None or findings.status is not FindingsStatus.OK or not findings.text:
                unread += 1
                continue
            for concept, any_plain in matcher.mentions(findings.text).items():
                if any_plain:
                    mentioned[concept] += 1
                else:
                    negated_only[concept] += 1
            row_labels = labels.get(row.study_id, {})
            for concept, label in active.items():
                reference[concept] += row_labels.get(label) in REFERENCE_VALUES
        per_split[split.upper()] = {
            "studies": len(split_rows),
            "no_findings": unread,
            "candidates": {
                c: {"mentioned": mentioned[c], "negated_only": negated_only[c]} for c in terms
            },
            "active": reference,
        }
    read = sum(s["studies"] - s["no_findings"] for s in per_split.values())
    combined = {
        c: {
            "mentioned": sum(s["candidates"][c]["mentioned"] for s in per_split.values()),
            "negated_only": sum(s["candidates"][c]["negated_only"] for s in per_split.values()),
        }
        for c in terms
    }
    for counts in combined.values():
        counts["for_researchers"] = bool(read) and counts["mentioned"] >= ATTENTION_SHARE * read
    return {
        "splits": per_split,
        "studies_read": read,
        "attention_share": ATTENTION_SHARE,
        "candidates": combined,
        "active": {c: sum(s["active"][c] for s in per_split.values()) for c in active},
    }


def _share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "-"


def _text(summary: dict[str, Any]) -> str:
    read = summary["studies_read"]
    splits = ", ".join(
        f"{name} {s['studies']} ({s['no_findings']} without usable Findings)"
        for name, s in summary["splits"].items()
    )
    lines = [
        f"frequency audit: {splits}; {read} Findings sections read",
        "",
        f"candidate concepts (a term as whole words; negated: a negation cue earlier in the "
        f"sentence; marked: mentioned in >= {summary['attention_share']:.0%})",
        f"{'concept':32} {'mentioned':>10} {'share':>7} {'negated only':>13}",
    ]
    ranked = sorted(summary["candidates"].items(), key=lambda kv: -kv[1]["mentioned"])
    for concept, c in ranked:
        mark = "  <- for the researchers" if c["for_researchers"] else ""
        lines.append(
            f"{concept:32} {c['mentioned']:>10} {_share(c['mentioned'], read):>7} "
            f"{c['negated_only']:>13}{mark}"
        )
    lines += [
        "",
        "active concepts (CheXpert label positive or uncertain, same studies)",
        f"{'concept':32} {'studies':>10} {'share':>7}",
    ]
    for concept, n in sorted(summary["active"].items(), key=lambda kv: -kv[1]):
        lines.append(f"{concept:32} {n:>10} {_share(n, read):>7}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
