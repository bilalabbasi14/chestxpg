"""A backend call that raises is logged at the backend boundary (spec §4.2, §12.3; B2.4):
status `error`, before the exception propagates, so the executor traces and counts it."""

from itertools import count

import pytest

from chestxpg.backends.scripted import UNPARSABLE, ScriptedTextLLM, ScriptedVLM
from chestxpg.backends.types import ClassifierRequest, ClassifierResponse, TextLLMRole
from chestxpg.enums import Outcome, RegionStatus
from chestxpg.executor import Backends, NodeContext
from chestxpg.executor.runners import ClassifierLabel, RunnerConfig, standard_runners
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph, Node, NodeType, SecondReadNode, VerifyEvidenceNode
from chestxpg.state import State
from chestxpg.vocab import Vocabulary
from tests.unit.executor.runners.conftest import STUDY, node_of, state_with

DOWN = RuntimeError("backend down")


class DownClassifier:
    def predict(self, request: ClassifierRequest) -> ClassifierResponse:
        raise DOWN


def _raising_visit(
    vocab: Vocabulary,
    graph: Graph,
    node: Node,
    backends: Backends,
    state: State | None = None,
    config: RunnerConfig | None = None,
) -> NodeContext:
    """Run one node whose backend raises; return its context (the calls it reported)."""
    ids = count(1)
    ctx = NodeContext(
        node=node,
        graph=graph,
        vocabulary=vocab,
        backends=backends,
        study=STUDY,
        step=0,
        calls_remaining=40,
        new_call_id=lambda: f"c{next(ids)}",
    )
    runner = standard_runners(vocab, config).factories[node.type](ctx)
    with pytest.raises(RuntimeError, match="backend down"):
        runner.run(state or state_with({r: RegionStatus.ASSESSED for r in vocab.region_ids()}))
    return ctx


def _logged(ctx: NodeContext) -> list[tuple[str, str, Outcome]]:
    return [(c.call_id, c.template_id, c.status) for c in ctx.calls]


def test_raising_vlm_call_is_logged_with_status_error(vocab: Vocabulary, graph: Graph) -> None:
    node = node_of(graph, "zoom_lung_right")
    ctx = _raising_visit(
        vocab, graph, node, make_backends(vlm=ScriptedVLM({"zoom:AIR_LEAK": [DOWN]}))
    )

    assert _logged(ctx) == [("c1", "zoom:AIR_LEAK", Outcome.ERROR)]
    (call,) = ctx.calls
    assert (call.raw_output, call.parsed_output) == ("", None)
    assert (call.meta.tokens_in, call.meta.tokens_out, call.meta.latency_s) == (0, 0, 0)


def test_region_read_whose_retry_raises_logs_both_calls(vocab: Vocabulary, graph: Graph) -> None:
    node = node_of(graph, "assess_heart")
    vlm = ScriptedVLM({"assess_region:heart": [UNPARSABLE], "assess_region:heart:strict": [DOWN]})
    ctx = _raising_visit(vocab, graph, node, make_backends(vlm=vlm))

    assert _logged(ctx) == [
        ("c1", "assess_region:heart", Outcome.PARSE_FAIL),
        ("c2", "assess_region:heart:strict", Outcome.ERROR),
    ]


def test_raising_text_llm_call_is_logged_with_status_error(vocab: Vocabulary, graph: Graph) -> None:
    """No node calls the text LLM since the verifier lost its review (researcher decision
    2026-11-23); the interface stays for the refiner (M7), so its wrapper is tested directly."""
    from chestxpg.backends.types import DecodingParams, TextLLMRequest
    from chestxpg.executor.runners._backends import log_failed_calls

    node = VerifyEvidenceNode(id="verify", type=NodeType.VERIFY_EVIDENCE, variant="V1_full")
    llm = ScriptedTextLLM({TextLLMRole.VERIFIER: [DOWN]})
    ctx = NodeContext(
        node=node,
        graph=graph,
        vocabulary=vocab,
        backends=make_backends(text_llm=llm),
        study=STUDY,
        step=0,
        calls_remaining=40,
        new_call_id=lambda: "c1",
    )
    log_failed_calls(ctx)
    request = TextLLMRequest(
        call_id="c1",
        role=TextLLMRole.VERIFIER,
        template_id="text_role_v1",
        decoding=DecodingParams(temperature=0),
    )
    with pytest.raises(RuntimeError, match="backend down"):
        ctx.backends.text_llm.generate(request)

    assert _logged(ctx) == [("c1", "text_role_v1", Outcome.ERROR)]


def test_raising_classifier_call_is_logged_with_status_error(
    vocab: Vocabulary, graph: Graph
) -> None:
    node = SecondReadNode(id="second_read", type=NodeType.SECOND_READ)
    table = {"effusion": ClassifierLabel(concept="PLEURAL_FLUID", threshold=0.5)}
    ctx = _raising_visit(
        vocab,
        graph,
        node,
        make_backends(classifier=DownClassifier()),
        config=RunnerConfig(classifier_table=table),
    )

    assert _logged(ctx) == [("c1", "second_read_v1", Outcome.ERROR)]
