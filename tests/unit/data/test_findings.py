"""Findings extraction (spec v0.7 §8.2, §8.3; decision 0014): the section up to the next header,
whitespace normalised, de-identification tokens kept as one placeholder, text never rewritten.
All report text here is invented."""

import pytest

findings = pytest.importorskip("chestxpg.data.findings")
extract_findings = findings.extract_findings
Status = findings.FindingsStatus

pytestmark = pytest.mark.integrity


def _ok(report: str) -> str:
    result = extract_findings(report)
    assert result.status is Status.OK, result
    text: str = result.text
    return text


# ---------------------------------------------------------------------------
# normal reports
# ---------------------------------------------------------------------------


def test_takes_the_section_up_to_the_next_header() -> None:
    report = (
        "FINAL REPORT\n EXAMINATION: CHEST\n\n INDICATION: Cough.\n\n"
        " FINDINGS:\n\n The lungs are clear.\n No effusion.\n\n IMPRESSION:\n\n Normal.\n"
    )

    assert _ok(report) == "The lungs are clear. No effusion."


def test_section_at_the_end_of_the_report_runs_to_the_end() -> None:
    assert _ok(" FINDINGS:\n The lungs are clear.\n") == "The lungs are clear."


def test_text_on_the_header_line_is_kept() -> None:
    assert _ok("FINDINGS: The lungs are clear.\nIMPRESSION: Normal.\n") == "The lungs are clear."


def test_whitespace_is_normalised_and_nothing_else_changes() -> None:
    report = "FINDINGS:\n  The  Lungs,\tare\n\n clear (PA view) -- see Note 3.  \nIMPRESSION: x\n"

    assert _ok(report) == "The Lungs, are clear (PA view) -- see Note 3."


def test_windows_line_endings() -> None:
    assert _ok("FINDINGS:\r\nThe lungs are clear.\r\nIMPRESSION:\r\nNormal.\r\n") == (
        "The lungs are clear."
    )


# ---------------------------------------------------------------------------
# odd headers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "header",
    ["FINDINGS:", "Findings:", "findings:", "FINDINGS :", "  FINDINGS:", "FINDING:", "FINDINGS"],
)
def test_spellings_of_the_findings_header(header: str) -> None:
    assert _ok(f"INDICATION: Cough.\n{header}\nThe lungs are clear.\n") == "The lungs are clear."


@pytest.mark.parametrize(
    "next_header",
    [
        "IMPRESSION:",
        "Impression:",
        "IMPRESSION :",
        "IMPRESSION",
        "CONCLUSION:",
        "RECOMMENDATION(S):",
        "RECOMMENDATIONS:",
        "NOTIFICATION:",
        "ADDENDUM:",
        "WET READ:",  # all capitals: a header, listed or not
        "PA AND LATERAL VIEWS:",
    ],
)
def test_spellings_of_the_next_header(next_header: str) -> None:
    report = f"FINDINGS:\nThe lungs are clear.\n{next_header}\nSomething else here.\n"

    assert _ok(report) == "The lungs are clear."


def test_a_listed_header_in_capitals_ends_the_section_mid_line() -> None:
    assert _ok("FINDINGS: The lungs are clear. IMPRESSION: Normal study.\n") == (
        "The lungs are clear."
    )


@pytest.mark.parametrize(
    "line",
    [
        "Lungs: clear on both sides.",  # a mixed-case label inside the section
        "Heart size: normal.",
        "AT 10:30 the film was taken.",  # a time, not a header
        "The impression: nothing here.",  # a listed word that does not start the line
    ],
)
def test_ordinary_text_with_a_colon_stays_in_the_section(line: str) -> None:
    assert _ok(f"FINDINGS:\nThe view is frontal.\n{line}\nIMPRESSION:\nNormal.\n") == (
        f"The view is frontal. {line}"
    )


def test_the_first_findings_section_is_taken() -> None:
    report = "FINDINGS:\nThe lungs are clear.\nFINDINGS:\nThe heart is enlarged today.\n"

    assert _ok(report) == "The lungs are clear."


def test_findings_is_found_after_a_header_like_preamble() -> None:
    report = "PA AND LATERAL VIEWS:\nTwo views.\nFINDINGS:\nThe lungs are clear.\n"

    assert _ok(report) == "The lungs are clear."


# ---------------------------------------------------------------------------
# de-identification tokens
# ---------------------------------------------------------------------------


def test_placeholder_token_is_kept() -> None:
    assert _ok("FINDINGS:\nDr. ___ reviewed the clear lungs.\n") == (
        "Dr. ___ reviewed the clear lungs."
    )


def test_a_longer_run_of_underscores_is_one_placeholder() -> None:
    assert _ok("FINDINGS:\nDr. ______ reviewed the clear lungs.\n") == (
        "Dr. ___ reviewed the clear lungs."
    )


def test_separate_placeholders_stay_separate() -> None:
    assert _ok("FINDINGS:\nOn ___ at ___ the lungs were clear.\n") == (
        "On ___ at ___ the lungs were clear."
    )


def test_one_or_two_underscores_are_not_a_token() -> None:
    assert _ok("FINDINGS:\nThe a_b and c__d lungs.\n") == "The a_b and c__d lungs."


# ---------------------------------------------------------------------------
# exclusions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "report",
    [
        "IMPRESSION:\nThe lungs are clear.\n",
        "The lungs are clear and there is no header.\n",
        "",
        "These findings: lungs clear.\n",  # not a header: mixed case and not listed
    ],
)
def test_no_findings_section(report: str) -> None:
    result = extract_findings(report)

    assert result.status is Status.NO_SECTION
    assert result.text is None


@pytest.mark.parametrize(
    "header", ["FINDINGS AND IMPRESSION:", "FINDINGS/IMPRESSION:", "Findings and impression:"]
)
def test_a_header_combining_findings_with_other_content_is_reported_apart(header: str) -> None:
    result = extract_findings(f"{header}\nThe lungs are clear today.\n")

    assert result.status is Status.COMBINED_HEADER
    assert result.text is None


def test_a_plain_findings_header_wins_over_a_combined_one() -> None:
    report = "FINDINGS AND IMPRESSION:\nOne two three.\nFINDINGS:\nThe lungs are clear.\n"

    assert _ok(report) == "The lungs are clear."


@pytest.mark.parametrize("body", ["___", "___ ___", "___. ___,", "______", "___ . ___"])
def test_only_placeholders(body: str) -> None:
    result = extract_findings(f"FINDINGS:\n{body}\nIMPRESSION:\nNormal.\n")

    assert result.status is Status.PLACEHOLDER_ONLY
    assert result.text is None


@pytest.mark.parametrize(
    "body",
    [
        "",
        "Clear.",
        "Lungs clear.",
        "...",
        "___ clear.",
        "___ ___ clear.",  # placeholders are not words
        "Lungs ___ clear.",
    ],
)
def test_fewer_than_three_words(body: str) -> None:
    result = extract_findings(f"FINDINGS:\n{body}\nIMPRESSION:\nNormal.\n")

    assert result.status is Status.TOO_SHORT
    assert result.text is None


@pytest.mark.parametrize("body", ["Lungs are clear.", "One two three", "___ lungs are clear."])
def test_three_words_are_enough(body: str) -> None:
    assert _ok(f"FINDINGS:\n{body}\nIMPRESSION:\nNormal.\n") == body
