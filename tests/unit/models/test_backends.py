"""The model backends behind the existing protocols (spec v0.7 §2, §4.2, §9.2, §12.3; decisions
0016, 0017), on a fake engine. Every call reports what §12.3 logs: model ID, revision,
quantisation, decoding (temperature, the token cap applied, seed), tokens in and out, latency,
GPU-seconds when the engine has them, and the template's hash; the raw reply untruncated and
the parsed object. Decoding is the request's: temperature 0 everywhere except PROBE (§9.2). A
template's system part goes to the model as the system message (decision 0017)."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from chestxpg.backends.types import (
    ControllerContext,
    DecodingParams,
    GuidanceContext,
    StateSummary,
    TextLLMRequest,
    TextLLMRole,
    VLMFreeTextRequest,
    VLMRequest,
)
from chestxpg.enums import RegionStatus
from chestxpg.models import (
    ModelConfig,
    ModelController,
    ModelGuidance,
    ModelTextLLM,
    ModelVLM,
    TemplateError,
    TemplateSet,
    load_template_set,
)
from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import FIXTURES_DIR
from tests.fakes.engines import FRAGMENTS, TEMPLATES, FakeEngine, template_set_file

REVISION = "b" * 40
IMAGE = "e" * 64
ZERO = DecodingParams(temperature=0)


def model(**changes: Any) -> ModelConfig:
    fields = {
        "family": "qwen2.5-vl",
        "model_id": "Qwen/Qwen2.5-VL-7B-Instruct",
        "revision": REVISION,
        "max_new_tokens": 512,
    }
    return ModelConfig.from_mapping(fields | changes)


@pytest.fixture
def templates(tmp_path: Path) -> TemplateSet:
    return load_template_set(template_set_file(tmp_path / "templates.yaml"))


@pytest.fixture(scope="module")
def vocab() -> Vocabulary:
    return load_vocabulary(FIXTURES_DIR / "vocab" / "validator.yaml")


def template_hash(key: str) -> str:
    template = TEMPLATES[key]
    parts = template if isinstance(template, dict) else {"user": template}
    content = {"system": parts.get("system"), "user": parts["user"], "fragments": FRAGMENTS}
    text = json.dumps(content, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def loader(image_ref: str, crop: str | None) -> str:
    return f"image {image_ref[:4]} {crop or 'full'}"


def region_request(**changes: Any) -> VLMRequest:
    fields: dict[str, Any] = {
        "call_id": "c1",
        "template_id": "assess_region:pleura",
        "image_ref": IMAGE,
        "finding_concepts": ["PLEURAL_FLUID", "AIR_LEAK", "OTHER"],
        "yes_no_concepts": ["PLEURAL_FLUID", "AIR_LEAK"],
        "output_schema_id": "region_findings_v2:pleura",
        "output_schema": {"type": "object"},
        "decoding": ZERO,
    }
    return VLMRequest(**(fields | changes))


# ---------------------------------------------------------------------------
# the VLM
# ---------------------------------------------------------------------------


def test_a_region_read_renders_its_template_and_gives_the_image(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    engine = FakeEngine(model(), ['{"findings": [], "yes_no": []}'])
    vlm = ModelVLM(engine, templates, loader, vocab)

    response = vlm.query(region_request(crop="crop:left", quality_flags=["pleura"]))

    (call,) = engine.calls
    assert call["system"] == "READER"
    assert call["prompt"] == (
        'ASSESS pleura: PLEURAL_FLUID=pleural fluid <"left"|"n/a">\n'
        'AIR_LEAK=air leak <"left"|"upper", "lower", "n/a">\nOTHER <"left", "n/a"> | '
        "PLEURAL_FLUID?\nAIR_LEAK? NOTE pleura"
    )
    assert call["images"] == ["image eeee crop:left"]
    assert response.raw_output == '{"findings": [], "yes_no": []}'
    assert response.parsed == {"findings": [], "yes_no": []}


def test_the_call_reports_every_field_the_log_needs(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    vlm = ModelVLM(FakeEngine(model(), ["{}"], gpu=True), templates, loader, vocab)

    meta = vlm.query(region_request()).meta

    assert (meta.model_id, meta.model_revision) == ("Qwen/Qwen2.5-VL-7B-Instruct", REVISION)
    assert meta.quantisation == "none/bfloat16"
    assert meta.decoding == DecodingParams(temperature=0, max_new_tokens=512, seed=None)
    assert meta.tokens_out == 1
    assert (meta.latency_s, meta.gpu_seconds) == (0.25, 0.25)
    assert meta.template_hash == template_hash("assess_region:*")


def test_on_the_cpu_there_are_no_gpu_seconds(templates: TemplateSet, vocab: Vocabulary) -> None:
    vlm = ModelVLM(FakeEngine(model()), templates, loader, vocab)

    assert vlm.query(region_request()).meta.gpu_seconds is None


def test_temperature_zero_is_greedy_and_the_token_cap_is_the_model_s(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    engine = FakeEngine(model())

    ModelVLM(engine, templates, loader, vocab).query(region_request())

    assert (engine.calls[0]["temperature"], engine.calls[0]["max_new_tokens"]) == (0, 512)


def test_a_lower_cap_in_the_request_wins_and_a_higher_one_does_not(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    engine = FakeEngine(model())
    vlm = ModelVLM(engine, templates, loader, vocab)

    low = vlm.query(region_request(decoding=DecodingParams(temperature=0, max_new_tokens=64)))
    vlm.query(region_request(decoding=DecodingParams(temperature=0, max_new_tokens=4096)))

    assert [c["max_new_tokens"] for c in engine.calls] == [64, 512]
    assert low.meta.decoding.max_new_tokens == 64


def test_a_probe_samples_at_its_temperature_with_its_seed(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    """§9.2: PROBE is the one exception to temperature 0, with a per-study seed (V7-15)."""
    engine = FakeEngine(model())
    probe = region_request(
        template_id="probe:AIR_LEAK",
        finding_concepts=["AIR_LEAK"],
        yes_no_concepts=[],
        output_schema_id="targeted_answer_v2",
        decoding=DecodingParams(temperature=0.7, seed=11),
    )

    meta = ModelVLM(engine, templates, loader, vocab).query(probe).meta

    assert engine.calls[0]["prompt"] == 'PROBE AIR_LEAK "right", "left", "bilateral", "n/a"'
    assert (engine.calls[0]["temperature"], engine.calls[0]["seed"]) == (0.7, 11)
    assert (meta.decoding.temperature, meta.decoding.seed) == (0.7, 11)


@pytest.mark.parametrize(("reply", "parsed"), [("not json", None), ("", None), ("[1]", None)])
def test_a_reply_that_is_not_an_object_is_unparsed_and_logged_raw(
    templates: TemplateSet, vocab: Vocabulary, reply: str, parsed: None
) -> None:
    vlm = ModelVLM(FakeEngine(model(), [reply]), templates, loader, vocab)

    response = vlm.query(region_request())

    assert response.raw_output == reply
    assert response.parsed is parsed


def test_a_template_the_set_lacks_is_an_error_before_any_generation(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    engine = FakeEngine(model())

    with pytest.raises(TemplateError):
        ModelVLM(engine, templates, loader, vocab).query(region_request(template_id="unknown_v9"))
    assert engine.calls == []


def test_a_free_text_request_is_one_full_image_and_no_parsing(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    """Arm A (§9.1): findings from the full image in one call, free text."""
    engine = FakeEngine(model(), ["Heart size is normal. No effusion."])
    request = VLMFreeTextRequest(
        call_id="a1", template_id="arm_a_findings_v1", image_ref=IMAGE, decoding=ZERO
    )

    response = ModelVLM(engine, templates, loader, vocab).describe(request)

    assert (engine.calls[0]["system"], engine.calls[0]["prompt"]) == ("RADIOLOGIST", "FINDINGS")
    assert engine.calls[0]["images"] == ["image eeee full"]
    assert response.raw_output == "Heart size is normal. No effusion."
    assert response.meta.template_hash == template_hash("arm_a_findings_v1")


def test_a_text_model_cannot_be_a_vlm(templates: TemplateSet, vocab: Vocabulary) -> None:
    with pytest.raises(ValueError, match="vision"):
        ModelVLM(FakeEngine(model(family="causal-lm")), templates, loader, vocab)


# ---------------------------------------------------------------------------
# the text roles
# ---------------------------------------------------------------------------


def test_the_text_llm_renders_the_role_s_request_and_sends_no_image(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    """I3: text models never see the image (§2, §4.2)."""
    engine = FakeEngine(model(), ['{"sentences": []}'])
    request = TextLLMRequest(
        call_id="t1", role=TextLLMRole.REPORT_WRITER, template_id="report_writer_v1", decoding=ZERO
    )

    response = ModelTextLLM(engine, templates, vocab).generate(request)

    assert engine.calls[0]["prompt"] == "WRITE []"
    assert engine.calls[0]["system"] is None
    assert engine.calls[0]["images"] == []
    assert response.parsed == {"sentences": []}
    assert response.meta.model_id == "Qwen/Qwen2.5-VL-7B-Instruct"  # the VLM in text mode


def _summary() -> StateSummary:
    return StateSummary(regions={"heart": RegionStatus.ASSESSED})


def test_guidance_returns_the_raw_advice_under_the_advice_cap(templates: TemplateSet) -> None:
    engine = FakeEngine(model(), ["Check the heart.\nSuggested action: none"])
    context = GuidanceContext(
        call_id="g1",
        template_id="guidance_v1",
        current_node="decide_heart",
        state_summary=_summary(),
        subgraph_hops=[["edge text"]],
        decoding=DecodingParams(temperature=0, max_new_tokens=120),
    )

    response = ModelGuidance(engine, templates).generate(context)

    assert response.advice_text == "Check the heart.\nSuggested action: none"
    assert engine.calls[0]["max_new_tokens"] == 120
    assert engine.calls[0]["images"] == []
    assert engine.calls[0]["prompt"] == "GUIDE decide_heart HOP 1\nedge text"


def test_the_controller_gives_action_reason_and_its_raw_reply(templates: TemplateSet) -> None:
    raw = '{"action": "zoom_heart", "reason": "border unclear"}'
    engine = FakeEngine(model(), [raw])
    context = ControllerContext(
        call_id="k1",
        template_id="controller_v1",
        state_summary=_summary(),
        advice="Check the heart.",
        calls_remaining=7,
        decoding=ZERO,
    )

    response = ModelController(engine, templates).choose(context, ["proceed", "zoom_heart"])

    assert (response.action, response.reason) == ("zoom_heart", "border unclear")
    assert response.raw_output == raw  # §12.3: the raw reply, not only the action
    assert engine.calls[0]["prompt"] == "CONTROL Check the heart. | proceed=go on\nzoom_heart | 7"


def test_an_unreadable_controller_reply_is_no_action(templates: TemplateSet) -> None:
    context = ControllerContext(
        call_id="k1",
        template_id="controller_v1",
        state_summary=_summary(),
        advice="",
        calls_remaining=0,
        decoding=ZERO,
    )

    response = ModelController(FakeEngine(model(), ["proceed!"]), templates).choose(
        context, ["proceed"]
    )

    assert response.action == ""
    assert response.raw_output == "proceed!"


def test_a_text_model_s_failure_propagates_for_the_executor_to_log(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    request = TextLLMRequest(
        call_id="t1",
        role=TextLLMRole.VERIFIER,
        template_id="verifier:V1",
        decoding=ZERO,
    )

    with pytest.raises(RuntimeError, match="out of memory"):
        ModelTextLLM(
            FakeEngine(model(), [RuntimeError("out of memory")]), templates, vocab
        ).generate(request)


# ---------------------------------------------------------------------------
# entry-ID aliases (decision 0017 amendment 2026-11-10)
# ---------------------------------------------------------------------------

STUDY_HASH = "cd" * 32


def _real(n: int) -> str:
    return f"{STUDY_HASH}:a1:c{n}:0"


def test_the_writer_s_aliased_reply_round_trips_to_the_real_ids(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    """The prompt shows aliases only; the raw reply is logged as written; the parsed reply
    the executor reads carries the real entry IDs."""
    from chestxpg.state import ReportSentence, SentenceKind

    planned = [
        ReportSentence(
            text="There is air leak.", entry_ids=[_real(2), _real(1)], kind=SentenceKind.FINDING
        ),
        ReportSentence(text="No big heart.", entry_ids=[_real(3)], kind=SentenceKind.NEGATIVE),
    ]

    def echo(prompt: str, images: list[Any]) -> str:  # the sentences in the order given
        shown = json.loads(prompt.removeprefix("WRITE "))
        return json.dumps({"sentences": [item["sentence"] for item in shown]})

    engine = FakeEngine(model(), [echo])
    request = TextLLMRequest(
        call_id="w",
        role=TextLLMRole.REPORT_WRITER,
        template_id="report_writer_v1",
        planned_sentences=planned,
        decoding=ZERO,
    )

    response = ModelTextLLM(engine, templates, vocab).generate(request)

    assert STUDY_HASH not in engine.calls[0]["prompt"]
    assert '"e1"' in response.raw_output and STUDY_HASH not in response.raw_output
    assert response.parsed is not None
    assert [s["entry_ids"] for s in response.parsed["sentences"]] == [
        [_real(2), _real(1)],
        [_real(3)],
    ]


def test_an_alias_the_prompt_did_not_show_is_left_unknown(
    templates: TemplateSet, vocab: Vocabulary
) -> None:
    from chestxpg.enums import Assertion, Side
    from tests.unit.executor.runners.conftest import entry

    evidence = [entry(_real(1), "AIR_LEAK", Assertion.PRESENT_DEFINITE, "pleura", Side.RIGHT)]
    engine = FakeEngine(model(), ['{"flags": [{"entry_ids": ["e1", "e2"], "reason": "x"}]}'])
    request = TextLLMRequest(
        call_id="v",
        role=TextLLMRole.VERIFIER,
        template_id="verifier:V1",
        evidence=evidence,
        decoding=ZERO,
    )

    response = ModelTextLLM(engine, templates, vocab).generate(request)

    assert response.parsed == {"flags": [{"entry_ids": [_real(1), "e2"], "reason": "x"}]}


def test_every_prompt_numbers_its_own_aliases(templates: TemplateSet, vocab: Vocabulary) -> None:
    from chestxpg.enums import Assertion, Side
    from tests.unit.executor.runners.conftest import entry

    engine = FakeEngine(model(), ['{"flags": []}'])
    llm = ModelTextLLM(engine, templates, vocab)
    for n in (4, 5):
        evidence = [entry(_real(n), "AIR_LEAK", Assertion.PRESENT_DEFINITE, "pleura", Side.RIGHT)]
        llm.generate(
            TextLLMRequest(
                call_id=f"v{n}",
                role=TextLLMRole.VERIFIER,
                template_id="verifier:V1",
                evidence=evidence,
                decoding=ZERO,
            )
        )

    assert [json.loads(c["prompt"].removeprefix("VERIFY "))["entry_id"] for c in engine.calls] == [
        "e1",
        "e1",
    ]
