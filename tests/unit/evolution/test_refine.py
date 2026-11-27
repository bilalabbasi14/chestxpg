"""The refiner round's proposal with retries, and the executable library (spec v0.8 §7.3;
decision 0024)."""

import itertools
from typing import Any

from chestxpg.backends.scripted import UNPARSABLE, ScriptedRefiner
from chestxpg.backends.types import DecodingParams
from chestxpg.evolution.library import executable_library
from chestxpg.evolution.refine import NO_JSON, REFINER_FAILED, propose
from chestxpg.vocab import load_vocabulary
from tests.conftest import FIXTURES_DIR

VALID = {"operations": [{"op": "delete_node", "id": "x"}], "rationale": "r"}
VOCAB = load_vocabulary(FIXTURES_DIR / "vocab" / "validator.yaml")
TEMPLATES = frozenset(
    (FIXTURES_DIR / "graphs" / "templates.txt").read_text(encoding="utf-8").split()
)


def run(script: list[Any]) -> tuple[Any, ScriptedRefiner]:
    refiner = ScriptedRefiner(script)
    ids = (f"c{n}" for n in itertools.count(1))
    proposal = propose(
        refiner,
        template_id="refiner_v1",
        graph={"graph_id": "g"},
        library={},
        statistics={"studies": 1},
        rejections=[],
        decoding=DecodingParams(temperature=0),
        new_call_id=lambda: next(ids),
    )
    return proposal, refiner


def test_valid_reply_first_time() -> None:
    proposal, refiner = run([VALID])
    assert proposal.operations is not None and proposal.failure is None
    assert [a.call_id for a in proposal.attempts] == ["c1"]
    assert refiner.requests[0].retry_code is None
    assert refiner.requests[0].output_schema["type"] == "object"


def test_retries_carry_the_failure_code_then_succeed() -> None:
    proposal, refiner = run([UNPARSABLE, {"operations": [{"op": "nope"}]}, VALID])
    assert proposal.operations is not None
    assert [a.failure for a in proposal.attempts][:2] == [NO_JSON, proposal.attempts[1].failure]
    assert proposal.attempts[1].failure is not None
    assert proposal.attempts[1].failure.startswith("schema: ")
    assert [r.retry_code for r in refiner.requests][:2] == [None, NO_JSON]


def test_three_failures_give_no_edit() -> None:
    proposal, refiner = run([UNPARSABLE])
    assert proposal.operations is None
    assert proposal.failure == REFINER_FAILED
    assert len(refiner.requests) == 3


def test_library_comes_from_templates_vocabulary_and_classifier() -> None:
    library = executable_library(VOCAB, TEMPLATES, {"BIG_HEART"})
    types = library["node_types"]
    assert {"covers": ["pleura"], "input": "crop:left"} in types["ASSESS_REGION"]["options"]
    assert {"covers": ["lung_right", "lung_left"], "input": "full_image"} in (
        types["ASSESS_REGION"]["options"]
    )
    assert types["SECOND_READ"] == {"concepts": ["BIG_HEART"]}
    assert types["PROBE"]["k"] == [3, 5]
    assert types["VERIFY_EVIDENCE"]["variant"] == ["V1", "V2", "V3"]
    assert set(library["fixed_node_types"]) == {"START", "END", "GENERATE_REPORT", "FINAL_CHECK"}
    active = set(VOCAB.active_concept_ids())
    assert set(types["ZOOM"]["concept"]) <= active


def test_a_reply_cut_off_at_the_cap_is_retried_as_too_long() -> None:
    from chestxpg.backends.scripted import meta
    from chestxpg.backends.types import RefinerResponse
    from chestxpg.evolution.refine import TOO_LONG

    capped = meta(tokens_out=8).model_copy(
        update={"decoding": DecodingParams(temperature=0, max_new_tokens=8)}
    )

    class CutOff(ScriptedRefiner):
        def propose(self, request: Any) -> RefinerResponse:
            self.requests.append(request)
            return RefinerResponse(raw_output='{"operations": [', parsed=None, meta=capped)

    refiner = CutOff()
    ids = (f"c{n}" for n in itertools.count(1))
    proposal = propose(
        refiner, template_id="refiner_v1", graph={}, library={}, statistics={}, rejections=[],
        decoding=DecodingParams(temperature=0), new_call_id=lambda: next(ids),
    )  # fmt: skip
    assert [a.failure for a in proposal.attempts] == [TOO_LONG] * 3
    assert [r.retry_code for r in refiner.requests] == [None, TOO_LONG, TOO_LONG]
