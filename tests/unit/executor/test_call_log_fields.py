"""Call-log fields that real models make necessary (spec v0.7 §12.3; decision 0016): the
controller's raw reply, not only the action read from it, and the hash of the template a
backend rendered. Backends that give neither (the scripted ones) are logged as before."""

from collections.abc import Sequence

from chestxpg.backends.scripted import ScriptedController, ScriptedGuidance
from chestxpg.backends.types import (
    ControllerContext,
    ControllerResponse,
    GuidanceContext,
    GuidanceResponse,
)
from chestxpg.vocab import Vocabulary
from tests.unit.executor.conftest import Run
from tests.unit.executor.test_decide import ADVICE, _with_fluid

RAW = '{"action": "probe_pleura", "reason": "repeat the read"}'
TEMPLATE_HASH = "9" * 64


class RawController(ScriptedController):
    def choose(self, context: ControllerContext, admissible: Sequence[str]) -> ControllerResponse:
        response = super().choose(context, admissible)
        return response.model_copy(update={"raw_output": RAW})


class HashingGuidance(ScriptedGuidance):
    def generate(self, context: GuidanceContext) -> GuidanceResponse:
        response = super().generate(context)
        meta = response.meta.model_copy(update={"template_hash": TEMPLATE_HASH})
        return response.model_copy(update={"meta": meta})


def _record(run: Run, template_id: str) -> object:
    (record,) = [r for r in run.tracer.calls if r.template_id == template_id]
    return record


def test_the_controller_s_raw_reply_is_logged(vocab: Vocabulary) -> None:
    run = Run(
        vocab,
        runners=_with_fluid(),
        guidance=ScriptedGuidance([ADVICE]),
        controller=RawController(["probe_pleura"]),
    )

    record = _record(run, "controller_v1")

    assert record.raw_output == RAW  # type: ignore[attr-defined]
    assert record.parsed_output == {"action": "probe_pleura", "reason": "scripted"}  # type: ignore[attr-defined]


def test_without_a_raw_reply_the_action_is_logged_as_before(vocab: Vocabulary) -> None:
    run = Run(
        vocab,
        runners=_with_fluid(),
        guidance=ScriptedGuidance([ADVICE]),
        controller=ScriptedController(["probe_pleura"]),
    )

    assert _record(run, "controller_v1").raw_output == "probe_pleura"  # type: ignore[attr-defined]


def test_a_backend_s_template_hash_is_logged(vocab: Vocabulary) -> None:
    run = Run(
        vocab,
        runners=_with_fluid(),
        guidance=HashingGuidance([ADVICE]),
        controller=ScriptedController(["probe_pleura"]),
    )

    assert _record(run, "guidance_v1").template_hash == TEMPLATE_HASH  # type: ignore[attr-defined]
    assert _record(run, "controller_v1").template_hash is None  # type: ignore[attr-defined]
