"""Reading a model's raw reply (decision 0016): the backend turns the raw text into the parsed
JSON object the runners check item by item, or None, and never repairs content. The raw text
is always logged untruncated (spec §12.3)."""

import pytest

from chestxpg.models.parsing import parse_controller, parse_json_object


@pytest.mark.parametrize(
    ("raw", "parsed"),
    [
        ('{"findings": [], "yes_no": []}', {"findings": [], "yes_no": []}),
        ('  {"a": 1}\n', {"a": 1}),
        ('```json\n{"a": 1}\n```', {"a": 1}),  # a fenced block, as chat models often reply
        ('```\n{"a": 1}\n```', {"a": 1}),
        ('Here it is: {"a": {"b": 2}} done', {"a": {"b": 2}}),  # the first object in the text
    ],
)
def test_a_json_object_is_read(raw: str, parsed: dict[str, object]) -> None:
    assert parse_json_object(raw) == parsed


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "no json here", "[1, 2]", '{"a": 1', "null", '{"a": 1,}'],
)
def test_anything_else_is_unparsed(raw: str) -> None:
    assert parse_json_object(raw) is None


def test_two_objects_give_the_first() -> None:
    assert parse_json_object('{"a": 1} then {"b": 2}') == {"a": 1}


def test_the_controller_s_reply_gives_its_action_and_reason() -> None:
    assert parse_controller('{"action": "zoom_heart", "reason": "unclear border"}') == (
        "zoom_heart",
        "unclear border",
    )


@pytest.mark.parametrize("raw", ["", "zoom_heart", '{"reason": "x"}', '{"action": 3}'])
def test_an_unreadable_controller_reply_is_no_action(raw: str) -> None:
    """The executor treats an inadmissible action, the empty one included, as proceed (§5.2)."""
    assert parse_controller(raw) == ("", "")
