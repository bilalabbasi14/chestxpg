"""Public exports the executor uses (decisions 0007, 0010)."""

from chestxpg.enums import Side
from chestxpg.validation import INPUT_CROP_SIDES, lint_terms, lint_text
from chestxpg.vocab import Vocabulary


def test_input_crop_sides() -> None:
    assert INPUT_CROP_SIDES == {
        "full_image": None,
        "crop:right": Side.RIGHT,
        "crop:left": Side.LEFT,
    }


def test_lint_text_is_the_b8_linter(vocab: Vocabulary) -> None:
    active, blocked = lint_terms(vocab)

    assert list(lint_text("small calcified granuloma", active, blocked, set())) == []
    assert list(lint_text("30% of reads", active, blocked, set()))  # numeric prior
    assert list(lint_text("old scarring", active, blocked, set()))  # inactive finding term
    assert "air leak" in active and "scarring" in blocked
