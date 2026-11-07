"""GREEN significant-error counts (spec v0.7 §10.1): the counts of categories (a)-(d) of the
"Clinically Significant Errors" section, (e) and (f) excluded, the count and not the GREEN ratio.

The output format is the one its authors document in their prompt template ("[Clinically
Significant Errors]:" then lines "(a) <Error Type>: <The number of errors>. <Error 1>; ...")
and parse in their code (StanfordAIMI GREEN, `parse_error_counts`): the section runs to the
first blank line; a section starting "No" has no errors; lines may be numbered (1)-(6) instead
of (a)-(f); a count is the number after ": " and before ".". The examples below are synthetic
outputs written in that format: the authors publish no raw example output."""

from collections.abc import Sequence

import pytest

from chestxpg.evaluation import (
    EvaluationError,
    GreenCategories,
    GreenEvaluator,
    ReportPair,
    StubGreenModel,
    parse_green_output,
)
from chestxpg.vocab import Vocabulary
from tests.unit.evaluation.conftest import study, vocabulary_with

FULL = """[Explanation]:
The candidate states a left effusion the reference does not, and misses two findings.

[Clinically Significant Errors]:
(a) False report of a finding in the candidate: 1. Left pleural effusion.
(b) Missing a finding present in the reference: 2. Enlarged heart; lung edema.
(c) Misidentification of a finding's anatomic location/position: 0.
(d) Misassessment of the severity of a finding: 1. Mild instead of moderate edema.
(e) Mentioning a comparison that isn't in the reference: 1. Compared with the prior study.
(f) Omitting a comparison detailing a change from a prior study: 0.

[Clinically Insignificant Errors]:
(a) False report of a finding in the candidate: 3. One; two; three.
(b) Missing a finding present in the reference: 0.
(c) Misidentification of a finding's anatomic location/position: 0.
(d) Misassessment of the severity of a finding: 0.
(e) Mentioning a comparison that isn't in the reference: 0.
(f) Omitting a comparison detailing a change from a prior study: 0.

[Matched Findings]:
1. Normal mediastinum.
"""

NUMBERED = """[Clinically Significant Errors]:
(1) False report of a finding in the candidate: 2. One; two.
(2) Missing a finding present in the reference: 0.
(3) Misidentification of a finding's anatomic location/position: 1. Side.
(4) Misassessment of the severity of a finding: 0.
(5) Mentioning a comparison that isn't in the reference: 4. Many.
(6) Omitting a comparison detailing a change from a prior study: 0.
"""

ZEROS = {letter: 0 for letter in "abcdef"}


# ---------------------------------------------------------------------------
# parsing (the authors' rules)
# ---------------------------------------------------------------------------

pytestmark = pytest.mark.integrity


def test_a_full_output_gives_all_six_counts() -> None:
    parsed = parse_green_output(FULL)

    assert parsed.section_found
    assert parsed.counts == {"a": 1, "b": 2, "c": 0, "d": 1, "e": 1, "f": 0}
    assert parsed.missing == ()


def test_the_insignificant_section_is_not_read_as_significant() -> None:
    assert parse_green_output(FULL).counts["a"] == 1  # not the insignificant (a): 3


def test_a_section_starting_with_no_has_no_errors() -> None:
    parsed = parse_green_output(
        "[Explanation]:\nSame findings.\n\n"
        "[Clinically Significant Errors]:\nNo clinically significant errors.\n\n"
        "[Matched Findings]:\n2. A; b.\n"
    )

    assert parsed.counts == ZEROS
    assert parsed.no_errors_stated
    assert parsed.missing == ()


def test_numbered_lines_are_read_as_letters() -> None:
    assert parse_green_output(NUMBERED).counts == {"a": 2, "b": 0, "c": 1, "d": 0, "e": 4, "f": 0}


def test_an_output_without_the_section_is_unparsed() -> None:
    parsed = parse_green_output("[Explanation]:\nThe reports agree.\n")

    assert not parsed.section_found
    assert parsed.counts is None


def test_a_missing_line_counts_zero_and_is_recorded() -> None:
    text = FULL.replace(
        "(d) Misassessment of the severity of a finding: 1. Mild instead of moderate edema.\n", ""
    )

    parsed = parse_green_output(text)

    assert parsed.counts is not None and parsed.counts["d"] == 0
    assert parsed.missing == ("d",)


def test_an_unreadable_count_counts_zero_and_is_recorded() -> None:
    text = FULL.replace("in the candidate: 1. Left", "in the candidate: one. Left")

    parsed = parse_green_output(text)

    assert parsed.counts is not None and parsed.counts["a"] == 0
    assert parsed.missing == ("a",)


def test_the_section_ends_at_the_first_blank_line() -> None:
    text = (
        "[Clinically Significant Errors]:\n"
        "(a) False report of a finding in the candidate: 1. One.\n"
        "\n"
        "(b) Missing a finding present in the reference: 2. Two.\n"
    )

    parsed = parse_green_output(text)

    assert parsed.counts is not None and (parsed.counts["a"], parsed.counts["b"]) == (1, 0)
    assert "b" in parsed.missing


def test_windows_line_endings_parse_the_same() -> None:
    assert parse_green_output(FULL.replace("\n", "\r\n")) == parse_green_output(FULL)


# ---------------------------------------------------------------------------
# the categories used come from the vocabulary
# ---------------------------------------------------------------------------


def test_categories_are_read_from_the_vocabulary(vocab: Vocabulary) -> None:
    categories = GreenCategories.from_vocabulary(vocab)

    assert categories.used == {
        "a": "false_finding",
        "b": "missed_finding",
        "c": "location_laterality",
        "d": "severity",
    }
    assert set(categories.excluded) == {"e", "f"}


@pytest.mark.parametrize(
    ("green", "message"),
    [
        (None, "green"),
        ({"categories_used": {"a": "x"}}, "categories_excluded"),
        (
            {
                "categories_used": {"a": "x", "g": "y"},
                "categories_excluded": {"b": "", "c": "", "d": "", "e": "", "f": ""},
            },
            "g",
        ),
        (
            {
                "categories_used": {"a": "x", "b": "y"},
                "categories_excluded": {"b": "", "c": "", "d": "", "e": "", "f": ""},
            },
            "b",
        ),
        ({"categories_used": {"a": "x"}, "categories_excluded": {"f": ""}}, "every category"),
        (
            {
                "categories_used": {"a": "x", "b": "x"},
                "categories_excluded": {"c": "", "d": "", "e": "", "f": ""},
            },
            "names",
        ),
    ],
)
def test_unusable_categories_are_refused(green: dict[str, object] | None, message: str) -> None:
    with pytest.raises(EvaluationError, match=message):
        GreenCategories.from_vocabulary(vocabulary_with(green=green))


# ---------------------------------------------------------------------------
# the evaluator: counts of the used categories only
# ---------------------------------------------------------------------------

PAIRS = [
    ReportPair(study_hash=study(1), generated="cand one", reference="ref one"),
    ReportPair(study_hash=study(2), generated="cand two", reference="ref two"),
    ReportPair(study_hash=study(3), generated="cand three", reference="ref three"),
]
OUTPUTS = {
    ("ref one", "cand one"): FULL,
    ("ref two", "cand two"): "No sections at all.",
}


class Recording(StubGreenModel):
    def __init__(self) -> None:
        super().__init__(OUTPUTS)
        self.batches: list[list[tuple[str, str]]] = []

    def judge(self, pairs: Sequence[tuple[str, str]]) -> list[str]:
        self.batches.append(list(pairs))
        return super().judge(pairs)


@pytest.fixture
def evaluator(vocab: Vocabulary) -> GreenEvaluator:
    return GreenEvaluator(Recording(), GreenCategories.from_vocabulary(vocab))


def test_the_count_is_the_sum_of_a_to_d_and_leaves_out_e_and_f(
    evaluator: GreenEvaluator,
) -> None:
    first = evaluator.score(PAIRS)[0]

    assert first.measures == {
        "false_finding": 1,
        "missed_finding": 2,
        "location_laterality": 0,
        "severity": 1,
        "significant_errors": 4,  # (e) = 1 is not counted
        "unparsed": 0,
        "missing_categories": 0,
    }


def test_an_unparsed_output_has_no_counts_and_is_counted(evaluator: GreenEvaluator) -> None:
    second = evaluator.score(PAIRS)[1]

    assert second.measures["significant_errors"] is None
    assert second.measures["false_finding"] is None
    assert second.measures["unparsed"] == 1


def test_the_stub_says_no_errors_for_an_unlisted_pair(evaluator: GreenEvaluator) -> None:
    third = evaluator.score(PAIRS)[2]

    assert third.measures["significant_errors"] == 0
    assert third.measures["unparsed"] == 0


def test_the_model_is_given_reference_then_candidate_in_one_batch(vocab: Vocabulary) -> None:
    model = Recording()
    GreenEvaluator(model, GreenCategories.from_vocabulary(vocab)).score(PAIRS)

    assert model.batches == [[(p.reference, p.generated) for p in PAIRS]]


def test_the_evaluator_is_marked_and_deterministic(evaluator: GreenEvaluator) -> None:
    batch = evaluator.score(PAIRS)

    assert evaluator.info.name == "green"
    assert batch[0].simulated
    assert evaluator.score(PAIRS) == batch
    assert [evaluator.score([p])[0] for p in PAIRS] == batch
