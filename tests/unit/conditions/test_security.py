"""No code execution: conditions are parsed into an own tree and interpreted (spec §3.3, §4.3).

Integrity tests: malicious input is rejected at parse time, nothing runs, and neither
`parse` nor `evaluate` calls eval/exec.
"""

import builtins
import io
import tokenize
from pathlib import Path

import pytest

import chestxpg.conditions
from chestxpg.conditions import ConditionError, evaluate, parse
from chestxpg.vocab import Vocabulary
from tests.unit.conditions.conftest import EXAMPLE, budget, entry, make_state

pytestmark = pytest.mark.integrity

MALICIOUS = [
    "__import__('os').system('echo pwned')",
    "any(__import__('os').system('x') == 0)",
    "e.__class__",
    "any(e.__class__ == 'x')",
    "any(e.concept.__class__ == 'x')",
    "any(e.concept.upper() == 'ALPHA')",
    "().__class__.__bases__",
    "region_status.__globals__",
    "calls_remaining.__code__ == 1",
    "(lambda: True)()",
    "any((lambda x: x)(e.concept) == 'ALPHA')",
    "[x for x in [1]]",
    "{x for x in [1]}",
    "{x: 1 for x in [1]}",
    "any(x for x in [1])",
    "any([e.concept == 'ALPHA' for e in []])",
    "getattr(e, 'concept') == 'ALPHA'",
    "eval('1') == 1",
    "exec('x = 1')",
    "compile('1', 'f', 'eval')",
    "globals()",
    "breakpoint()",
    "any(e.concept[0] == 'A')",
    "f'{1}' == 'x'",
    "(x := 1) == 1",
    "any(*[e.concept == 'ALPHA'])",
    "any(e.concept == 'ALPHA', key=1)",
    "any(e.concept == 'ALPHA') if True else False",
    "{'a': 1}",
    "b'x' == b'x'",
    "not __debug__",
    "...",
    "await x",
    "yield 1",
]


@pytest.mark.parametrize("text", MALICIOUS)
def test_malicious_input_rejected_at_parse_time(vocab: Vocabulary, text: str) -> None:
    with pytest.raises(ConditionError):
        parse(text, vocab)


def test_rejected_input_never_runs(vocab: Vocabulary, tmp_path: Path) -> None:
    target = tmp_path / "pwned"
    payloads = [
        f"open({str(target)!r}, 'w')",
        f"any(open({str(target)!r}, 'w') == 1)",
        f"__import__('pathlib').Path({str(target)!r}).touch()",
    ]
    for text in payloads:
        with pytest.raises(ConditionError):
            parse(text, vocab)

    assert not target.exists()


def test_parse_and_evaluate_never_call_eval_or_exec(
    vocab: Vocabulary, monkeypatch: pytest.MonkeyPatch
) -> None:
    def tripwire(*args: object, **kwargs: object) -> None:
        raise AssertionError("eval/exec called")

    monkeypatch.setattr(builtins, "eval", tripwire)
    monkeypatch.setattr(builtins, "exec", tripwire)

    condition = parse(EXAMPLE, vocab)
    assert evaluate(condition, make_state([entry()]), budget=budget()) is True


def test_package_source_has_no_eval_exec_or_compile() -> None:
    """Static check: no call to eval/exec/compile/__import__ in the conditions package."""
    forbidden = {"eval", "exec", "compile", "__import__"}
    package = Path(chestxpg.conditions.__file__).parent
    found = []
    for path in sorted(package.glob("*.py")):
        tokens = tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline)
        found += [f"{path.name}:{t.start[0]}" for t in tokens if t.string in forbidden]

    assert found == []
