"""Reading a model's raw reply (decision 0016). The parsed object is what the runners check item
by item (§2, §5.2); this module never repairs or completes content, and the raw reply is
always logged as it came (§12.3).

The rule: strip the reply; if it is a fenced block (```json ... ``` or ``` ... ```), take its
inside; then the first JSON object in the text, from its first `{`. Anything else, or a
top-level value that is not an object, is unparsed (None).
"""

import json
import re
from typing import Any

_FENCE = re.compile(r"^```[A-Za-z]*\s*\n(.*?)\n?```\s*$", re.DOTALL)
_DECODER = json.JSONDecoder()


def parse_json_object(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1).strip()
    start = text.find("{")
    if start < 0:
        return None
    try:
        value, _ = _DECODER.raw_decode(text, start)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def parse_controller(raw: str) -> tuple[str, str]:
    """(action, reason) from a reply {"action": ..., "reason": ...}; ("", "") otherwise. The
    executor treats an inadmissible action, the empty one included, as proceed (§5.2)."""
    parsed = parse_json_object(raw)
    if parsed is None or not isinstance(parsed.get("action"), str):
        return "", ""
    reason = parsed.get("reason")
    return parsed["action"], reason if isinstance(reason, str) else ""
