"""Findings extraction from a free-text report (spec v0.7 §8.2, §8.3; decision 0014).

The section runs from the Findings header to the next section header. Whitespace is normalised
and de-identification tokens are kept as one placeholder; the text is otherwise never changed.

A header is, at the start of a line and followed by a colon: a name in the lists below in any
case, or any phrase in capitals. A listed name in capitals also counts anywhere in a line, and
a listed name counts alone on a line without a colon.
"""

import re
from dataclasses import dataclass
from enum import StrEnum

# DRAFT(spec§8.3): the section-header lists, to be reviewed on PILOT reports. MIMIC-CXR documents
# no section structure; these names are assumed.
FINDINGS_HEADERS = frozenset({"FINDINGS", "FINDING"})
COMBINED_HEADERS = frozenset(
    {
        "FINDINGS AND IMPRESSION",
        "FINDINGS AND IMPRESSIONS",
        "FINDINGS/IMPRESSION",
        "FINDINGS / IMPRESSION",
        "IMPRESSION AND FINDINGS",
        "IMPRESSION/FINDINGS",
    }
)
OTHER_HEADERS = frozenset(
    {
        "ADDENDUM",
        "ASSESSMENT",
        "CLINICAL HISTORY",
        "CLINICAL INDICATION",
        "CLINICAL INFORMATION",
        "COMMENT",
        "COMMENTS",
        "COMPARISON",
        "COMPARISONS",
        "CONCLUSION",
        "CONCLUSIONS",
        "DIAGNOSIS",
        "EXAM",
        "EXAMINATION",
        "FINAL REPORT",
        "HISTORY",
        "IMPRESSION",
        "IMPRESSIONS",
        "INDICATION",
        "INDICATIONS",
        "INTERPRETATION",
        "NOTIFICATION",
        "OPINION",
        "REASON FOR EXAM",
        "REASON FOR EXAMINATION",
        "RECOMMENDATION",
        "RECOMMENDATION(S)",
        "RECOMMENDATIONS",
        "SUMMARY",
        "TECHNIQUE",
        "WET READ",
    }
)
_LISTED = FINDINGS_HEADERS | COMBINED_HEADERS | OTHER_HEADERS

PLACEHOLDER = "___"  # MIMIC-CXR's de-identification token
MIN_WORDS = 3  # spec §8.2

_NAME = r"[A-Za-z][A-Za-z ,()/&'-]*?"
_AT_LINE_START = re.compile(rf"^[ \t]*({_NAME})[ \t]*:", re.MULTILINE)
_ALONE_ON_A_LINE = re.compile(rf"^[ \t]*({_NAME})[ \t]*$", re.MULTILINE)
_IN_A_LINE = re.compile(
    r"(?<![A-Za-z])("
    + "|".join(re.escape(name) for name in sorted(_LISTED, key=len, reverse=True))
    + r")[ \t]*:"
)
_TOKEN = re.compile(r"_{3,}")
_FINDING_WORD = re.compile(r"\bFINDINGS?\b")


class FindingsStatus(StrEnum):
    OK = "ok"
    NO_SECTION = "no_section"
    COMBINED_HEADER = "combined_header"  # reported apart from NO_SECTION (decision 0014)
    PLACEHOLDER_ONLY = "placeholder_only"
    TOO_SHORT = "too_short"


@dataclass(frozen=True)
class Findings:
    """`text` is set only for an OK status."""

    status: FindingsStatus
    text: str | None = None


@dataclass(frozen=True)
class _Header:
    start: int
    end: int
    name: str
    in_capitals: bool


def _canonical(name: str) -> str:
    return " ".join(name.upper().split())


def _headers(report: str) -> list[_Header]:
    """Every section header of the report, in order, without overlaps."""
    found: list[_Header] = []
    for match in _AT_LINE_START.finditer(report):
        raw = match.group(1)
        if _canonical(raw) in _LISTED or raw.isupper():
            found.append(_Header(match.start(), match.end(), _canonical(raw), raw.isupper()))
    for match in _ALONE_ON_A_LINE.finditer(report):
        raw = match.group(1)
        if _canonical(raw) in _LISTED:
            found.append(_Header(match.start(), match.end(), _canonical(raw), raw.isupper()))
    for match in _IN_A_LINE.finditer(report):
        found.append(_Header(match.start(), match.end(), match.group(1), True))
    found.sort(key=lambda header: (header.start, -header.end))
    headers: list[_Header] = []
    for header in found:
        if not headers or header.start >= headers[-1].end:
            headers.append(header)
    return headers


def _is_combined(header: _Header) -> bool:
    """A header holding Findings with something else (`FINDINGS AND IMPRESSION`, or any other
    phrase in capitals naming them): such a section's reference would not be Findings alone."""
    return header.name in COMBINED_HEADERS or (
        header.in_capitals
        and header.name not in FINDINGS_HEADERS
        and _FINDING_WORD.search(header.name) is not None
    )


def _is_word(token: str) -> bool:
    return any(character.isalnum() for character in token)


def extract_findings(report: str) -> Findings:
    """The report's Findings, or why it has none usable: no section, a combined header, only
    placeholders, or fewer than `MIN_WORDS` words (placeholders are not words)."""
    text = report.replace("\r\n", "\n").replace("\r", "\n")
    headers = _headers(text)
    start = next((i for i, h in enumerate(headers) if h.name in FINDINGS_HEADERS), None)
    if start is None:
        combined = any(_is_combined(header) for header in headers)
        return Findings(FindingsStatus.COMBINED_HEADER if combined else FindingsStatus.NO_SECTION)
    end = headers[start + 1].start if start + 1 < len(headers) else len(text)
    section = _TOKEN.sub(PLACEHOLDER, " ".join(text[headers[start].end : end].split()))
    tokens = section.split()
    words = sum(_is_word(token.replace("_", "")) for token in tokens)
    if words == 0 and PLACEHOLDER in section:
        return Findings(FindingsStatus.PLACEHOLDER_ONLY)
    if words < MIN_WORDS:
        return Findings(FindingsStatus.TOO_SHORT)
    return Findings(FindingsStatus.OK, section)
