"""The §3.1 example graph against the real draft vocabulary (integrity; decision 0009).

The §3.1 example is a partial graph: no START or END, its edge targets a ZOOM node that
is not in the graph, and its DECIDE and VERIFY_EVIDENCE nodes have no NEXT edge. It must be
reported invalid; its own edge text must not trip B8.
"""

import pytest

from chestxpg.validation import CheckId, validate_file
from chestxpg.vocab import load_vocabulary
from tests.conftest import FIXTURES_DIR, SPEC_VOCAB_PATH

pytestmark = pytest.mark.integrity

SPEC_EXAMPLE = FIXTURES_DIR / "graphs" / "valid" / "spec_3_1_example.json"
TEMPLATES = frozenset({"assess_region:pleura"})
V7_3 = "B2.1: every node but END needs one NEXT edge (V7-3), not implemented yet"


@pytest.mark.xfail(strict=True, reason=V7_3)
def test_spec_example_is_reported_invalid_with_the_expected_checks() -> None:
    result = validate_file(SPEC_EXAMPLE, load_vocabulary(SPEC_VOCAB_PATH), TEMPLATES)

    # B1: decide_pleura and verify have no NEXT edge; B2: no START/END, dangling edge
    # target; B5: the call cap is still "<set from P0>"
    assert {f.check for f in result.failed} == {CheckId.B1, CheckId.B2, CheckId.B5}
    assert {s.check for s in result.skipped} >= {CheckId.I1, CheckId.I2, CheckId.I4}
    assert not result.ok


@pytest.mark.xfail(strict=True, reason=V7_3)
def test_spec_example_fails_b7_without_its_template() -> None:
    result = validate_file(SPEC_EXAMPLE, load_vocabulary(SPEC_VOCAB_PATH), frozenset())

    assert {f.check for f in result.failed} == {CheckId.B1, CheckId.B2, CheckId.B5, CheckId.B7}


def test_spec_example_edge_text_passes_the_linter_unchanged() -> None:
    """Spec text must not trip our own linter (guidance and pitfalls of the §3.1 edge)."""
    result = validate_file(SPEC_EXAMPLE, load_vocabulary(SPEC_VOCAB_PATH), TEMPLATES)

    assert CheckId.B8 not in {f.check for f in result.failed}
    assert CheckId.B9 not in {f.check for f in result.failed}
