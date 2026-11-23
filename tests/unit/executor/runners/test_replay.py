"""Replaying a logged reply through the runners' own parser, for run diagnostics (decision
0019; spec v0.7 §5.2, §12.3). The replay names why a reply or an item failed as a reason from a
closed set and, where there is one, the schema field: never a value from the reply.
"""

from typing import Any

import pytest

from chestxpg.enums import Assertion, Outcome, Side
from chestxpg.vocab import Vocabulary


def f(concept: str, **changes: Any) -> dict[str, Any]:
    item = {
        "region": "lung_right",
        "concept": concept,
        "assertion": "indeterminate",
        "side": "right",
        "zone": "upper",
        "severity": "n/a",
    }
    return {k: v for k, v in (item | changes).items() if v is not None}


def _replay(
    vocab: Vocabulary, parsed: Any, *, raw: str = "{}", status: Outcome = Outcome.OK
) -> Any:
    from chestxpg.executor.runners import replay_region_reply

    return replay_region_reply(vocab, "assess_region:lung_right", raw, parsed, status)


def _issues(replayed: Any) -> list[tuple[str, str | None]]:
    return [(i.kind.value, i.field) for i in replayed.issues]


def test_a_valid_item_is_an_answer_with_no_issue(vocab: Vocabulary) -> None:
    replayed = _replay(vocab, {"findings": [f("LUNG_SPOT")], "yes_no": []})

    assert replayed.issues == [] and replayed.call_issue is None
    (answer,) = replayed.answers
    assert (answer.concept, answer.assertion, answer.side) == (
        "LUNG_SPOT",
        Assertion.INDETERMINATE,
        Side.RIGHT,
    )


@pytest.mark.parametrize("zone", [None, "zz-nowhere"], ids=["missing", "invalid"])
def test_a_finding_kept_with_its_zone_set_to_n_a_is_an_answer_with_no_issue(
    vocab: Vocabulary, zone: str | None
) -> None:
    """Decision 0010 amendment 2026-11-20: the runner keeps it, so the replay does too."""
    replayed = _replay(vocab, {"findings": [f("LUNG_SPOT", zone=zone)], "yes_no": []})

    assert replayed.issues == []
    (answer,) = replayed.answers
    assert (answer.concept, answer.zone.value) == ("LUNG_SPOT", "n/a")


@pytest.mark.parametrize(
    ("item", "issue"),
    [
        (f("LUNG_SPOT", assertion="zz-not-an-assertion"), ("invalid_enum", "assertion")),
        (f("LUNG_SPOT", assertion=None), ("missing_key", "assertion")),
        (f("LUNG_SPOT", side=5), ("wrong_type", "side")),
        (f("LUNG_SPOT", region="zz-somewhere"), ("invalid_enum", "region")),
        (f("no zz-such-thing"), ("concept_unmapped", "concept")),
        (f("LUNG_SPOT", note="zz-extra"), ("unexpected_key", None)),
        ("zz-a bare string", ("wrong_type", "findings")),
    ],
    ids=["enum", "missing", "type", "region", "unmapped", "extra-key", "not-an-object"],
)
def test_a_dropped_item_names_its_reason_and_schema_field(
    vocab: Vocabulary, item: Any, issue: tuple[str, str | None]
) -> None:
    replayed = _replay(vocab, {"findings": [item], "yes_no": []})

    assert replayed.answers == []
    assert _issues(replayed) == [issue]


@pytest.mark.parametrize(
    ("raw", "parsed", "status", "issue"),
    [
        ("  ", None, Outcome.REFUSED, ("empty_reply", None)),
        (
            '{"findings": [], "yes_no": []}',
            {"findings": [], "yes_no": []},
            Outcome.REFUSED,
            ("refusal", None),
        ),
        ("zz-prose, no object", None, Outcome.PARSE_FAIL, ("not_json", None)),
        ('{"yes_no": []}', {"yes_no": []}, Outcome.PARSE_FAIL, ("missing_key", "findings")),
        ('{"findings": "zz"}', {"findings": "zz"}, Outcome.PARSE_FAIL, ("wrong_type", "findings")),
        (
            '{"findings": [], "yes_no": 1}',
            {"findings": [], "yes_no": 1},
            Outcome.PARSE_FAIL,
            ("wrong_type", "yes_no"),
        ),
    ],
    ids=["empty", "refusal", "not-json", "no-findings", "findings-type", "yes-no-type"],
)
def test_a_failed_call_names_its_reason(
    vocab: Vocabulary, raw: str, parsed: Any, status: Outcome, issue: tuple[str, str | None]
) -> None:
    replayed = _replay(vocab, parsed, raw=raw, status=status)

    assert (replayed.call_issue.kind.value, replayed.call_issue.field) == issue
    assert replayed.answers == [] and replayed.issues == []


def test_a_yes_no_answer_is_replayed_too(vocab: Vocabulary) -> None:
    parsed = {
        "findings": [],
        "yes_no": [{"region": "lung_right", "concept": "AIR_LEAK", "answer": "absent"}],
    }
    (answer,) = _replay(vocab, parsed).answers

    assert (answer.concept, answer.assertion, answer.from_yes_no) == (
        "AIR_LEAK",
        Assertion.ABSENT,
        True,
    )


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("assess_region:lung_right", (["lung_right"], None)),
        ("assess_region:lung_right:strict", (["lung_right"], None)),
        (
            "assess_region:lung_right+lung_left:crop_right:strict",
            (["lung_right", "lung_left"], Side.RIGHT),
        ),
        ("assess_region:nowhere", None),
        ("zoom:LUNG_SPOT", None),
        ("quality_v1", None),
    ],
)
def test_the_region_template_names_its_covers_and_crop(
    vocab: Vocabulary, template: str, expected: Any
) -> None:
    """Spec v0.7 §3.4 B7: an ASSESS_REGION template names its own covers and input, so a
    logged call can be replayed without the graph."""
    from chestxpg.executor.runners import region_template

    assert region_template(vocab, template) == expected


@pytest.mark.parametrize(
    ("raw", "parsed", "status", "issue"),
    [
        ('{"assertion": "absent"}', {"assertion": "absent"}, Outcome.OK, None),
        ("", None, Outcome.PARSE_FAIL, ("empty_reply", None)),
        ("zz", None, Outcome.PARSE_FAIL, ("not_json", None)),
        ("{}", {}, Outcome.PARSE_FAIL, ("missing_key", "assertion")),
        (
            '{"assertion": "zz"}',
            {"assertion": "zz"},
            Outcome.PARSE_FAIL,
            ("invalid_enum", "assertion"),
        ),
        ('{"assertion": 1}', {"assertion": 1}, Outcome.PARSE_FAIL, ("wrong_type", "assertion")),
        (
            '{"assertion": "absent", "side": "zz"}',
            {"assertion": "absent", "side": "zz"},
            Outcome.PARSE_FAIL,
            ("invalid_enum", "side"),
        ),
    ],
    ids=["ok", "empty", "not-json", "missing", "enum", "type", "side"],
)
def test_a_targeted_reply_names_its_reason(
    raw: str, parsed: Any, status: Outcome, issue: tuple[str, str | None] | None
) -> None:
    from chestxpg.executor.runners import replay_targeted_reply

    found = replay_targeted_reply(raw, parsed, status)

    assert (None if found is None else (found.kind.value, found.field)) == issue


@pytest.mark.xfail(strict=True, reason="the replay does not report not_seen items yet")
def test_a_not_seen_item_is_replayed_as_not_seen_not_as_an_issue(vocab: Vocabulary) -> None:
    """The checklist value (researcher decision 2026-11-23): counted apart, never a drop."""
    replayed = _replay(vocab, {"findings": [f("LUNG_SPOT", assertion="not_seen")], "yes_no": []})

    assert replayed.answers == [] and replayed.issues == []
    assert replayed.not_seen == [("lung_right", "LUNG_SPOT")]
