"""Loader for the OTHER placeholder words (task 3d round 2; decision 0010 amendment
2026-11-24). The words live in a committed config file, never in code:

    placeholder_texts: [<word>, ...]

An OTHER item whose whole text is one of them names no finding and is dropped (`ItemParser`).
"""

from pathlib import Path
from typing import Any

import yaml

DEFAULT_OTHER_TEXT = Path("config") / "other_text.yaml"
# the run manifest's config key that records the words a run used (sorted)
OTHER_PLACEHOLDERS_KEY = "other_placeholders"
_KEY = "placeholder_texts"


class OtherTextError(ValueError):
    pass


def load_other_placeholders(path: Path) -> frozenset[str]:
    """The placeholder words, lower-cased, as `RunnerConfig.other_placeholders`."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise OtherTextError(f"cannot read the OTHER text file {path}: {e}") from e
    try:
        data: Any = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise OtherTextError(f"{path}: cannot parse YAML: {e}") from None
    if not isinstance(data, dict) or set(data) != {_KEY}:
        raise OtherTextError(f"{path}: needs exactly the top-level key {_KEY!r}")
    words = data[_KEY]
    if not isinstance(words, list) or not words:
        raise OtherTextError(f"{path}: {_KEY} must be a non-empty list")
    if not all(isinstance(w, str) and w.strip() for w in words):
        raise OtherTextError(f"{path}: every word in {_KEY} must be a non-empty string")
    return frozenset(w.strip().lower() for w in words)


def recorded_placeholders(config: dict[str, Any]) -> frozenset[str]:
    """The words a run's manifest config records; none for a run that predates them."""
    return frozenset(config.get(OTHER_PLACEHOLDERS_KEY, []))
